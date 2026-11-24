"""Thực nghiệm E3: bảo mật (SRS 8.1; FR-02, FR-06, FR-09, NFR-12, NFR-13, NFR-14).

  uv run --with "boto3[crt]" python scripts/e3_security.py <bước>

Dùng tài khoản thử của scripts/e2e_dev.py (chạy `e2e_dev.py setup` trước, `e2e_dev.py cleanup` sau cùng).

  live      (a) Tạo buổi qua API, phát bằng ffmpeg khoảng 12 phút. Kiểm: không đăng nhập 401, người ngoài lớp 404,
            có token 200, không token 403, token sửa chữ ký 403, và token thật sau khi hết hạn 10 phút bị 403.
            Cuối cùng giáo viên kết thúc buổi (bản ghi dùng cho bước replay).
  replay    (b) Chờ buổi của bước live RECORDED. Kiểm: có signed cookie 200; không cookie 403; cookie sửa chữ ký
            403; cookie của buổi này mở bản ghi của kênh khác 403.
  iam       (c) Policy simulator cho từng role (API, ffmpeg, 6 Lambda): thao tác ngoài quyền phải implicitDeny/
            explicitDeny, kèm vài thao tác được phép để đối chứng. Thêm phép thử thật: ECS task tạm bằng role API
            gọi các thao tác vô hại ngoài quyền (xóa key không tồn tại trong ivs/, liệt kê job Transcribe...) và
            ghi mã lỗi AccessDenied thật. Không có thao tác nào đọc secret hay xóa dữ liệu thật.
  network   (d) RDS: PubliclyAccessible, DNS ra IP riêng, nối TCP 5432 từ máy này phải thất bại; NFR-14: mã hóa S3,
            RDS, rds.force_ssl, CloudFront chỉ HTTPS, secret có trong Secrets Manager (chỉ tên), không có khóa
            trong repo.
  all       live, replay, iam, network

Kết quả: scripts/out/e3-results.json (mỗi kiểm tra: tên, đạt hay không, mã trả về).
"""

import json
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import e2e_dev as e2e  # noqa: E402
from exp_common import Env, load, save  # noqa: E402

RESULTS = "e3-results.json"
STATE = "e3-state.json"
results = load(RESULTS) or []


def check(group, name, ok, detail=""):
    results.append({"at": datetime.now(UTC).isoformat(), "group": group, "name": name, "pass": bool(ok),
                    "detail": str(detail)[:300]})
    save(RESULTS, results)
    print(("PASS " if ok else "FAIL ") + f"[{group}] {name}" + (f"  [{detail}]" if detail != "" else ""), flush=True)


def get(url, cookies=None):
    req = urllib.request.Request(url)
    if cookies:
        req.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()))
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(400).decode(errors="replace"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(200).decode(errors="replace"), e.headers


def tokens():
    st = e2e.load()
    if not st.get("users"):
        sys.exit("Chưa có tài khoản thử: chạy scripts/e2e_dev.py setup trước")
    return st, {w: e2e.token_for(st, w) for w in ("teacher", "student", "outsider")}


# ---------------------------------------------------------------- (a)
def live(env: Env):
    st_e2e, tok = tokens()
    t, s, o = tok["teacher"], tok["student"], tok["outsider"]
    code, cls = e2e.http("POST", "/api/classes", t, {"name": "E3 bảo mật"})
    e2e.http("POST", "/api/classes/join", s, {"join_code": cls["join_code"]})
    code, ses = e2e.http("POST", f"/api/classes/{cls['id']}/sessions", t,
                         {"title": "E3 kiểm token xem", "scheduled_at": datetime.now(UTC).isoformat()})
    sid = ses["id"]
    b = e2e.http("GET", f"/api/sessions/{sid}/broadcast", t)[1]
    save(STATE, {"class_id": cls["id"], "session_id": sid})
    duration = 12 * 60 + 30
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(duration), "-c:v", "libx264",
           "-preset", "veryfast", "-b:v", "1500k", "-g", "60", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
           "-ar", "48000", "-f", "flv", b["ingest_endpoint"] + b["stream_key"]]
    proc = subprocess.Popen(cmd)
    try:
        t0 = time.time()
        while time.time() - t0 < 90:
            if e2e.http("GET", f"/api/sessions/{sid}/status", s)[1].get("session_status") == "LIVE":
                break
            time.sleep(3)
        time.sleep(10)
        code, _ = e2e.http("GET", f"/api/sessions/{sid}/playback")
        check("a", "không đăng nhập lấy playback -> 401", code == 401, code)
        code, _ = e2e.http("GET", f"/api/sessions/{sid}/playback", o)
        check("a", "người ngoài lớp lấy playback -> 404", code == 404, code)
        code, pb = e2e.http("GET", f"/api/sessions/{sid}/playback", s)
        check("a", "thành viên lớp lấy URL + token", code == 200 and pb.get("mode") == "live", code)
        if code != 200:
            return
        url, token = pb["url"], pb["token"]
        bare = url.split("?")[0]
        c, body, _ = get(url)
        check("a", "có token -> playlist 200", c == 200 and "#EXTM3U" in body, c)
        c, _, _ = get(bare)
        check("a", "không token -> chặn", c in (401, 403), c)
        bad = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
        c, _, _ = get(f"{bare}?token={bad}")
        check("a", "token sửa chữ ký -> chặn", c in (401, 403), c)
        expires = datetime.fromisoformat(pb["expires_at"].replace("Z", "+00:00"))
        wait_s = (expires - datetime.now(UTC)).total_seconds() + 30
        print(f"Chờ token hết hạn ({expires.isoformat()}, khoảng {wait_s / 60:.1f} phút)...", flush=True)
        time.sleep(max(0, wait_s))
        c, _, _ = get(url)
        check("a", "token thật đã hết hạn (10 phút) -> chặn", c in (401, 403), f"{c} lúc {datetime.now(UTC):%H:%M:%S}")
        code, pb2 = e2e.http("GET", f"/api/sessions/{sid}/playback", s)
        c, _, _ = get(pb2.get("url", "")) if code == 200 else (code, "", None)
        check("a", "lấy token mới thì xem tiếp được", c == 200, c)
    finally:
        proc.terminate()
        proc.wait()
        code, _ = e2e.http("POST", f"/api/sessions/{sid}/end", e2e.token_for(st_e2e, "teacher"))
        print("Giáo viên kết thúc buổi:", code)


# ---------------------------------------------------------------- (b)
def _cookies_from(headers):
    out = {}
    for raw in headers.get_all("Set-Cookie") or []:
        name, _, rest = raw.partition("=")
        out[name.strip()] = rest.split(";", 1)[0]
    return out


def replay(env: Env):
    st = load(STATE)
    if not st:
        sys.exit("Chạy bước live trước")
    _, tok = tokens()
    sid = st["session_id"]
    t0 = time.time()
    while time.time() - t0 < 600:
        cur = e2e.http("GET", f"/api/sessions/{sid}/status", tok["student"])[1]
        if cur.get("recording_status") == "RECORDED":
            break
        time.sleep(10)
    req = urllib.request.Request(e2e.BASE + f"/api/sessions/{sid}/playback",
                                 headers={"Authorization": f"Bearer {tok['student']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        pb = json.loads(r.read())
        cookies = _cookies_from(r.headers)
    check("b", "API trả URL xem lại + 3 cookie CloudFront", pb.get("mode") == "replay" and
          {"CloudFront-Policy", "CloudFront-Signature", "CloudFront-Key-Pair-Id"} <= cookies.keys(), list(cookies))
    url = pb["url"]
    c, body, _ = get(url, cookies)
    check("b", "có signed cookie -> playlist 200", c == 200 and "#EXTM3U" in body, c)
    c, _, _ = get(url)
    check("b", "không cookie -> 403", c == 403, c)
    bad = dict(cookies, **{"CloudFront-Signature": cookies["CloudFront-Signature"][:-6] + "AAAAAA"})
    c, _, _ = get(url, bad)
    check("b", "cookie sửa chữ ký -> 403", c == 403, c)
    # Bản ghi của một kênh khác trong bucket
    own = re.search(r"/ivs/v1/\d+/([^/]+)/", url).group(1)
    other = None
    s3 = env.client("s3")
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=env.bucket, Prefix=f"ivs/v1/{env.account}/"):
        for o in page.get("Contents", []):
            if o["Key"].endswith("media/hls/master.m3u8") and f"/{own}/" not in o["Key"]:
                other = o["Key"]
                break
        if other:
            break
    if other:
        domain = url.split("/ivs/")[0]
        c, _, _ = get(f"{domain}/{other}", cookies)
        check("b", "cookie của buổi này mở bản ghi kênh khác -> 403", c == 403, f"{c} {other.split('/')[3]}")
    else:
        check("b", "cookie của buổi này mở bản ghi kênh khác -> 403", False, "không có bản ghi kênh khác để thử")


# ---------------------------------------------------------------- (c)
_PROBE = r"""
import json, os, boto3
from botocore.exceptions import ClientError
bucket = os.environ["RECORDINGS_BUCKET"]; region = os.environ.get("AWS_REGION", "ap-south-1")
probes = {
  "s3:DeleteObject ivs/ (key không tồn tại)": lambda: boto3.client("s3").delete_object(Bucket=bucket, Key="ivs/e3-probe-khong-ton-tai"),
  "s3:GetObject ivs/ (key không tồn tại)": lambda: boto3.client("s3").get_object(Bucket=bucket, Key="ivs/e3-probe-khong-ton-tai"),
  "s3:ListBucket": lambda: boto3.client("s3").list_objects_v2(Bucket=bucket, MaxKeys=1),
  "transcribe:ListTranscriptionJobs": lambda: boto3.client("transcribe", region_name=region).list_transcription_jobs(MaxResults=1),
  "states:ListStateMachines": lambda: boto3.client("stepfunctions", region_name=region).list_state_machines(maxResults=1),
  "rds:DescribeDBInstances": lambda: boto3.client("rds", region_name=region).describe_db_instances(MaxRecords=20),
  "iam:ListUsers": lambda: boto3.client("iam").list_users(MaxItems=1),
  "lambda:ListFunctions": lambda: boto3.client("lambda", region_name=region).list_functions(MaxItems=1),
}
out = {}
for name, fn in probes.items():
    try:
        fn(); out[name] = "ALLOWED"
    except ClientError as e:
        out[name] = e.response["Error"]["Code"]
print("EXP_RESULT " + json.dumps(out))
"""


def _role_arn_of(env: Env, function_name):
    return env.client("lambda").get_function_configuration(FunctionName=function_name)["Role"]


def iam_checks(env: Env):
    ecs, iam = env.client("ecs"), env.client("iam")
    api_td = ecs.describe_services(cluster=env.cluster, services=[env.api_service])["services"][0]["taskDefinition"]
    api_role = ecs.describe_task_definition(taskDefinition=api_td)["taskDefinition"]["taskRoleArn"]
    ffmpeg_role = ecs.describe_task_definition(taskDefinition=env.pipeline["FfmpegTaskDefinition"])[
        "taskDefinition"]["taskRoleArn"]
    p = env.pipeline
    roles = {"api-task": api_role, "ffmpeg-task": ffmpeg_role}
    for key, out in [("dispatcher", "DispatcherName"), ("transcribe-step", "TranscribeStepName"),
                     ("summarize", "SummarizeName"), ("publish", "PublishName"), ("status-sync", "StatusSyncName"),
                     ("reconciler", "ReconcilerName")]:
        roles[key] = _role_arn_of(env, p[out])
    b = f"arn:aws:s3:::{env.bucket}"
    sm = env.state_machine_arn
    db_arn = f"arn:aws:rds:{env.session.region_name}:{env.account}:db:*"
    secret = f"arn:aws:secretsmanager:{env.session.region_name}:{env.account}:secret:syncstream/{env.stage}/*"
    deny = {  # thao tác ngoài quyền, phải bị từ chối
        "api-task": [("s3:DeleteObject", f"{b}/ivs/x"), ("s3:GetObject", f"{b}/ivs/x"), ("s3:PutObject", f"{b}/derived/x"),
                     ("rds:DeleteDBInstance", db_arn), ("transcribe:StartTranscriptionJob", "*"),
                     ("states:StopExecution", "*"), ("iam:CreateUser", "*"), ("ecs:RunTask", "*")],
        "ffmpeg-task": [("s3:PutObject", f"{b}/ivs/x"), ("s3:DeleteObject", f"{b}/ivs/x"),
                        ("s3:PutObject", f"{b}/derived/x/transcript.json"), ("ivs:DeleteChannel", "*"),
                        ("secretsmanager:GetSecretValue", secret), ("states:StartExecution", sm)],
        "dispatcher": [("s3:DeleteObject", f"{b}/ivs/x"), ("s3:PutObject", f"{b}/derived/x"),
                       ("ivs:DeleteChannel", "*"), ("transcribe:StartTranscriptionJob", "*")],
        "transcribe-step": [("s3:PutObject", f"{b}/ivs/x"), ("s3:GetObject", f"{b}/ivs/x"),
                            ("rds:DeleteDBInstance", db_arn), ("ivs:DeleteChannel", "*")],
        "summarize": [("s3:GetObject", f"{b}/ivs/x"), ("s3:PutObject", f"{b}/derived/x/audio.m4a"),
                      ("transcribe:StartTranscriptionJob", "*"), ("states:StartExecution", sm)],
        "publish": [("s3:PutObject", f"{b}/derived/x/summary.json"), ("s3:DeleteObject", f"{b}/ivs/x"),
                    ("states:StartExecution", sm), ("ivs:DeleteChannel", "*")],
        "status-sync": [("s3:GetObject", f"{b}/ivs/x"), ("ivs:DeleteChannel", "*"), ("states:StartExecution", sm)],
        "reconciler": [("s3:DeleteObject", f"{b}/ivs/x"), ("s3:PutObject", f"{b}/ivs/x"),
                       ("transcribe:StartTranscriptionJob", "*"), ("iam:CreateUser", "*")],
    }
    allow = {  # đối chứng: thao tác role cần dùng, phải được phép
        "api-task": [("ivs:CreateChannel", f"arn:aws:ivs:{env.session.region_name}:{env.account}:channel/x")],
        "ffmpeg-task": [("s3:PutObject", f"{b}/derived/x/audio.m4a")],
        "dispatcher": [("states:StartExecution", sm)],
        "transcribe-step": [("transcribe:StartTranscriptionJob",
                             f"arn:aws:transcribe:{env.session.region_name}:{env.account}:transcription-job/ss-x")],
        "summarize": [("s3:PutObject", f"{b}/derived/x/summary.json")],
        "publish": [("s3:GetObject", f"{b}/derived/x/summary.json")],
        "status-sync": [("states:DescribeExecution", sm.replace(":stateMachine:", ":execution:") + ":ss-x")],
        "reconciler": [("states:StartExecution", sm)],
    }
    matrix = {}
    for role, arn in roles.items():
        for expected, cases in (("deny", deny[role]), ("allow", allow[role])):
            for action, resource in cases:
                r = iam.simulate_principal_policy(PolicySourceArn=arn, ActionNames=[action],
                                                  ResourceArns=[resource])["EvaluationResults"][0]
                decision = r["EvalDecision"]
                ok = (decision != "allowed") if expected == "deny" else (decision == "allowed")
                matrix.setdefault(role, []).append({"action": action, "resource": resource, "decision": decision,
                                                    "expected": expected})
                check("c", f"{role}: {action} {resource.split(':::')[-1][-40:]} -> mong {expected}", ok, decision)
    save("e3-iam-matrix.json", {"roles": roles, "matrix": matrix})
    print("Chạy phép thử thật bằng role API trong ECS task tạm...", flush=True)
    probe = env.run_in_api_task(_PROBE, {})
    for name, code in probe.items():
        ok = code in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation")
        check("c", f"role API gọi thật {name} -> AccessDenied", ok, code)


# ---------------------------------------------------------------- (d) + NFR-14
def network(env: Env):
    rds = env.client("rds")
    dbs = [d for d in rds.describe_db_instances()["DBInstances"] if d["DBInstanceIdentifier"].startswith(
        f"syncstream-{env.stage}-data")]
    if not dbs:
        check("d", "tìm thấy RDS của stage", False, "không có")
        return
    db = dbs[0]
    host, port = db["Endpoint"]["Address"], db["Endpoint"]["Port"]
    check("d", "RDS PubliclyAccessible = false", db["PubliclyAccessible"] is False, db["PubliclyAccessible"])
    ips = sorted({ai[4][0] for ai in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)})
    private = all(ip.startswith(("10.", "172.", "192.168.")) for ip in ips)
    check("d", "DNS của RDS chỉ ra địa chỉ riêng", private, ips)
    try:
        socket.create_connection((host, port), timeout=5).close()
        check("d", "nối TCP 5432 từ internet thất bại", False, "nối được")
    except OSError as exc:
        check("d", "nối TCP 5432 từ internet thất bại", True, type(exc).__name__)
    check("nfr14", "RDS mã hóa lưu trữ", db["StorageEncrypted"], db.get("KmsKeyId", "")[-20:])
    params = {}
    for pg in db["DBParameterGroups"]:
        for page in rds.get_paginator("describe_db_parameters").paginate(DBParameterGroupName=pg["DBParameterGroupName"]):
            params.update({x["ParameterName"]: x.get("ParameterValue") for x in page["Parameters"]})
    check("nfr14", "RDS rds.force_ssl = 1", params.get("rds.force_ssl") == "1", params.get("rds.force_ssl"))
    s3 = env.client("s3")
    for bucket in (env.bucket, f"syncstream-web-{env.account}" if env.stage == "dev" else
                   f"syncstream-web-{env.stage}-{env.account}",
                   f"syncstream-materials-{env.account}" if env.stage == "dev" else
                   f"syncstream-materials-{env.stage}-{env.account}"):
        try:
            rules = s3.get_bucket_encryption(Bucket=bucket)["ServerSideEncryptionConfiguration"]["Rules"]
            algo = rules[0]["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"]
            pab = s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
            check("nfr14", f"{bucket}: SSE-S3 và chặn truy cập công khai", algo == "AES256" and all(pab.values()),
                  f"{algo} {pab}")
        except Exception as exc:  # noqa: BLE001
            check("nfr14", f"{bucket}: SSE-S3 và chặn truy cập công khai", False, exc)
    cfn = env.client("cloudfront")
    dists = [d for d in cfn.list_distributions()["DistributionList"].get("Items", [])
             if d.get("Comment") == f"SyncStream {env.stage}"]
    for d in dists:
        behaviors = [d["DefaultCacheBehavior"]] + d.get("CacheBehaviors", {}).get("Items", [])
        pols = {bh.get("PathPattern", "*"): bh["ViewerProtocolPolicy"] for bh in behaviors}
        check("nfr14", f"CloudFront {d['DomainName']}: mọi behavior chỉ HTTPS",
              all(v in ("redirect-to-https", "https-only") for v in pols.values()), pols)
    names = []
    for page in env.client("secretsmanager").get_paginator("list_secrets").paginate(
            Filters=[{"Key": "name", "Values": [f"syncstream/{env.stage}/"]}]):
        names += [s["Name"] for s in page["SecretList"]]
    check("nfr14", "khóa ký token, khóa cookie, mật khẩu DB nằm trong Secrets Manager (chỉ xem tên)",
          any("ivs-playback" in n for n in names) and any("cloudfront-replay" in n for n in names)
          and any(n.endswith("/db") for n in names), names)
    repo = pathlib.Path(__file__).resolve().parents[1]
    hits = subprocess.run(["git", "grep", "-nIE", r"AKIA[0-9A-Z]{16}|-----BEGIN (EC |RSA )?PRIVATE KEY|sk_[a-z]+_[A-Za-z0-9]{20,}"],
                          cwd=repo, capture_output=True, text=True).stdout.strip()
    check("nfr14", "repo không chứa access key, private key hay stream key", hits == "", hits[:200])


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    steps = {"live": live, "replay": replay, "iam": iam_checks, "network": network}
    if step not in (*steps, "all"):
        sys.exit(__doc__)
    env = Env()
    print(f"Tài khoản {env.account}, stage {env.stage}", flush=True)
    start = len(results)
    for name in (steps if step == "all" else [step]):
        steps[name](env)
    mine = results[start:]
    fails = [r for r in mine if not r["pass"]]
    print(f"\n{len(mine) - len(fails)}/{len(mine)} PASS (tích lũy trong scripts/out/{RESULTS})")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
