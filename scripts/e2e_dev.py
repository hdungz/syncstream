"""Test đầu-cuối SyncStream dev trên AWS thật.

  uv run --with "boto3[crt]" --with websockets python scripts/e2e_dev.py <bước>

Thứ tự: setup, api, chat, stream, after, s3check, ffmpeg_task, cleanup. Cần môi trường đã bật
(scripts/aws-resume.sh) và ffmpeg ở máy (phát thay OBS).

Mật khẩu tài khoản thử sinh ngẫu nhiên, chỉ nằm trong scripts/.e2e-state.json, không in ra; bước cleanup xóa tài khoản.
"""

import asyncio
import json
import pathlib
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

import boto3

BASE = "https://dq0e5fo2btoub.cloudfront.net"
POOL = "ap-south-1_ptfzU8wIL"
CLIENT = "cbe4tg153g8dhckl2fssq238p"
REGION = "ap-south-1"
STATE = pathlib.Path(__file__).with_name(".e2e-state.json")  # có mật khẩu tài khoản thử, đã gitignore
USERS = {"teacher": "Giáo viên Thử", "student": "Học sinh Thử", "outsider": "Người Ngoài"}

sess = boto3.Session(profile_name="hdung", region_name=REGION)
idp = sess.client("cognito-idp")
results: list[tuple[str, bool, str]] = []


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(st):
    STATE.write_text(json.dumps(st, indent=1))
    STATE.chmod(0o600)


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def http(method, path, token=None, body=None, headers=None, url=None):
    req = urllib.request.Request(url or BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode(errors="replace"))
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw.decode(errors="replace")[:200]


def token_for(st, who):
    r = idp.initiate_auth(ClientId=CLIENT, AuthFlow="USER_PASSWORD_AUTH",
                          AuthParameters={"USERNAME": st["users"][who]["email"], "PASSWORD": st["users"][who]["pw"]})
    return r["AuthenticationResult"]["AccessToken"]


def setup():
    st = load()
    st.setdefault("users", {})
    tag = secrets.token_hex(3)
    for who, name in USERS.items():
        if who in st["users"]:
            continue
        email = f"ss-e2e-{who}-{tag}@example.com"
        pw = "Aa1" + secrets.token_urlsafe(18)
        idp.admin_create_user(UserPoolId=POOL, Username=email, MessageAction="SUPPRESS",
                              UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"},
                                              {"Name": "name", "Value": name}])
        idp.admin_set_user_password(UserPoolId=POOL, Username=email, Password=pw, Permanent=True)
        if who == "teacher":
            idp.admin_add_user_to_group(UserPoolId=POOL, Username=email, GroupName="teacher")
        st["users"][who] = {"email": email, "pw": pw}
    save(st)
    print("users:", {k: v["email"] for k, v in st["users"].items()})


def api():
    st = load()
    t, s, o = (token_for(st, w) for w in ("teacher", "student", "outsider"))
    code, _ = http("GET", "/healthz"); check("healthz 200", code == 200, code)
    code, _ = http("GET", "/"); check("web index 200", code == 200, code)
    code, body = http("GET", "/classes/abc"); check("SPA route trả index.html", code == 200 and "<div id=\"root\"" in str(body), code)
    code, _ = http("GET", "/api/classes"); check("không token → 401", code == 401, code)
    code, _ = http("GET", "/api/classes", headers={"X-Debug-Role": "teacher", "X-Debug-User": "x"})
    check("header debug bị bỏ qua → 401", code == 401, code)
    code, _ = http("GET", "/api/classes", token="eyJhbGciOiJSUzI1NiJ9.e30.xx"); check("token giả → 401", code == 401, code)
    code, _ = http("POST", "/api/classes", s, {"name": "x"}); check("học sinh tạo lớp → 403", code == 403, code)

    code, cls = http("POST", "/api/classes", t, {"name": "E2E Điện toán đám mây"})
    check("giáo viên tạo lớp 201", code == 201 and cls.get("join_code"), code)
    code, _ = http("POST", "/api/classes/join", s, {"join_code": cls["join_code"]}); check("học sinh ghi danh", code in (200, 201), code)
    code, mine = http("GET", "/api/classes", s); check("học sinh thấy lớp", code == 200 and any(c["id"] == cls["id"] for c in mine), code)
    check("học sinh không thấy mã lớp", all(c.get("join_code") is None for c in mine if c["id"] == cls["id"]))

    t0 = time.time()
    code, ses = http("POST", f"/api/classes/{cls['id']}/sessions", t,
                     {"title": "E2E buổi phát thử", "scheduled_at": "2026-11-06T15:00:00Z"})
    check("tạo buổi (kênh IVS + phòng chat) 201", code == 201, f"{code} {time.time() - t0:.1f}s")
    sid = ses["id"]
    code, b = http("GET", f"/api/sessions/{sid}/broadcast", t)
    check("giáo viên lấy stream key", code == 200 and b.get("stream_key", "").startswith("sk_"), code)
    code, _ = http("GET", f"/api/sessions/{sid}/broadcast", s); check("học sinh lấy stream key → 403", code == 403, code)
    code, _ = http("GET", f"/api/sessions/{sid}", o); check("người ngoài lớp → 404", code == 404, code)
    code, _ = http("GET", f"/api/sessions/{sid}/playback", s); check("playback khi chưa phát → 409", code == 409, code)
    code, ct = http("POST", f"/api/sessions/{sid}/chat-token", t)
    check("chat token giáo viên có DELETE/DISCONNECT", code == 200 and "DISCONNECT_USER" in ct.get("capabilities", []), code)
    code, ct = http("POST", f"/api/sessions/{sid}/chat-token", s)
    check("chat token học sinh chỉ SEND", code == 200 and ct.get("capabilities") == ["SEND_MESSAGE"], code)
    code, _ = http("POST", f"/api/sessions/{sid}/chat-token", o); check("người ngoài chat token → 404", code == 404, code)
    code, st_ = http("GET", f"/api/sessions/{sid}/status", s)
    check("status SCHEDULED/NONE/NOT_STARTED", code == 200 and (st_["session_status"], st_["recording_status"],
          st_["processing_status"]) == ("SCHEDULED", "NONE", "NOT_STARTED"), str(st_))
    st.update(class_id=cls["id"], session_id=sid, ingest=b["ingest_endpoint"], stream_key=b["stream_key"])
    save(st)


def status(st, tok):
    return http("GET", f"/api/sessions/{st['session_id']}/status", tok)[1]


def stream():
    """Phát 150 giây bằng ffmpeg (thay OBS), kiểm LIVE và token xem trong lúc phát."""
    st = load()
    s, o = token_for(st, "student"), token_for(st, "outsider")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re",
           "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
           "-t", "150", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "1500k", "-g", "60", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-f", "flv", st["ingest"] + st["stream_key"]]
    p = subprocess.Popen(cmd)
    t0 = time.time()
    live = None
    while time.time() - t0 < 90:
        cur = status(st, s)
        if cur.get("session_status") == "LIVE":
            live = time.time() - t0
            break
        time.sleep(3)
    check("trạng thái chuyển LIVE khi bắt đầu phát", live is not None, f"{live:.0f}s" if live else "quá 90s")
    time.sleep(10)
    code, pb = http("GET", f"/api/sessions/{st['session_id']}/playback", s)
    check("học sinh lấy URL phát + token", code == 200 and pb.get("mode") == "live", code)
    if code == 200:
        url = pb["url"]
        bare = url.split("?")[0]
        c1, body = http("GET", "", url=url)
        check("S0.03 có token → playlist 200", c1 == 200 and "#EXTM3U" in str(body), c1)
        c2, _ = http("GET", "", url=bare); check("S0.03 không token → bị chặn", c2 in (401, 403), c2)
        tok = pb["token"]
        bad = tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")
        c3, _ = http("GET", "", url=f"{bare}?token={bad}"); check("S0.03 token sửa chữ ký → bị chặn", c3 in (401, 403), c3)
        st["playback_bare"] = bare
    code, _ = http("GET", f"/api/sessions/{st['session_id']}/playback", o); check("người ngoài playback → 404", code == 404, code)
    st["stream_started"] = t0
    save(st)
    p.wait()
    st["stream_stopped"] = time.time()
    save(st)
    print("ffmpeg exit", p.returncode)


def after():
    """Sau khi dừng phát: buổi vẫn LIVE; giáo viên bấm kết thúc; chờ RECORDED (sau cửa sổ nối 60 s)."""
    st = load()
    s, t = token_for(st, "student"), token_for(st, "teacher")
    # Stream End của IVS đến sau khi dừng phát khoảng 5–15 giây.
    deadline = time.time() + 45
    cur = status(st, s)
    while cur["stream_online"] and time.time() < deadline:
        time.sleep(3)
        cur = status(st, s)
    check("dừng phát không tự kết thúc buổi", cur["session_status"] == "LIVE" and cur["stream_online"] is False, str(cur))
    code, _ = http("POST", f"/api/sessions/{st['session_id']}/end", s); check("học sinh kết thúc buổi → 403", code == 403, code)
    code, body = http("POST", f"/api/sessions/{st['session_id']}/end", t)
    check("giáo viên kết thúc buổi", code == 200 and body["session_status"] == "ENDED", code)
    code, _ = http("GET", f"/api/sessions/{st['session_id']}/broadcast", t); check("hết lấy stream key sau khi kết thúc → 409", code == 409, code)
    t0 = time.time()
    seen = {}
    while time.time() - t0 < 420:
        cur = status(st, s)
        for k in ("session_status", "recording_status"):
            seen.setdefault(f"{k}={cur[k]}", round(time.time() - t0))
        if cur["recording_status"] == "RECORDED" and cur["session_status"] == "ENDED":
            break
        time.sleep(5)
    print("thời điểm thấy trạng thái (giây sau khi dừng):", seen)
    check("ENDED sau khi giáo viên kết thúc", "session_status=ENDED" in seen, seen.get("session_status=ENDED"))
    check("RECORDED sau khi ghi hình kết thúc", "recording_status=RECORDED" in seen, seen.get("recording_status=RECORDED"))
    code, ses = http("GET", f"/api/sessions/{st['session_id']}", s)
    code, pb = http("GET", f"/api/sessions/{st['session_id']}/playback", s)
    check("playback sau khi ghi → mode replay", code == 200 and pb.get("mode") == "replay", code)


def chat():
    """Học sinh gửi tin, giáo viên nhận và xóa; học sinh nhận sự kiện xóa."""
    import websockets

    st = load()
    t, s = token_for(st, "teacher"), token_for(st, "student")
    ct = http("POST", f"/api/sessions/{st['session_id']}/chat-token", t)[1]["token"]
    cs = http("POST", f"/api/sessions/{st['session_id']}/chat-token", s)[1]["token"]
    url = f"wss://edge.ivschat.{REGION}.amazonaws.com"

    async def run():
        async with websockets.connect(url, subprotocols=[ct]) as wt, websockets.connect(url, subprotocols=[cs]) as ws:
            text = "xin chào thầy " + secrets.token_hex(2)
            t0 = time.time()
            await ws.send(json.dumps({"Action": "SEND_MESSAGE", "RequestId": "r1", "Content": text}))
            msg = None
            while time.time() - t0 < 10:
                m = json.loads(await asyncio.wait_for(wt.recv(), 10))
                if m.get("Type") == "MESSAGE" and m.get("Content") == text:
                    msg = m
                    break
            check("giáo viên nhận tin của học sinh", msg is not None, f"{(time.time() - t0) * 1000:.0f} ms")
            if msg:
                check("tin có tên hiển thị", msg["Sender"]["Attributes"].get("displayName") == USERS["student"],
                      msg["Sender"]["Attributes"])
                await wt.send(json.dumps({"Action": "DELETE_MESSAGE", "RequestId": "r2", "Id": msg["Id"], "Reason": "test"}))
                got = False
                t1 = time.time()
                while time.time() - t1 < 10:
                    m = json.loads(await asyncio.wait_for(ws.recv(), 10))
                    if m.get("Type") == "EVENT" and m.get("EventName") == "aws:DELETE_MESSAGE":
                        got = True
                        break
                check("học sinh nhận sự kiện xóa tin", got)
            await ws.send(json.dumps({"Action": "DELETE_MESSAGE", "RequestId": "r3", "Id": "x", "Reason": "x"}))
            m = json.loads(await asyncio.wait_for(ws.recv(), 10))
            check("học sinh không có quyền xóa tin", m.get("Type") == "ERROR", m.get("ErrorMessage"))

    asyncio.run(run())


def s3check():
    """S0.04: cấu trúc bản ghi trên S3 và recording-ended.json."""
    st = load()
    s3 = sess.client("s3")
    db_prefix = None
    acct = "505464394550"
    bucket = f"syncstream-recordings-{acct}"
    chan = sess.client("ivs").list_channels(filterByName=f"ss-{st['session_id']}")["channels"]
    chan_id = chan[0]["arn"].rsplit("/", 1)[1] if chan else None
    check("kênh IVS của buổi tồn tại", chan_id is not None)
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"ivs/v1/{acct}/{chan_id}/"):
        keys += [o["Key"] for o in page.get("Contents", [])]
    ended = [k for k in keys if k.endswith("events/recording-ended.json")]
    check("có recording-ended.json", len(ended) == 1, len(ended))
    if ended:
        db_prefix = ended[0][: -len("events/recording-ended.json")]
        doc = json.loads(s3.get_object(Bucket=bucket, Key=ended[0])["Body"].read())
        print("recording-ended.json:", json.dumps({k: doc.get(k) for k in ("recording_status", "recording_duration_ms",
              "recording_started_at", "recording_ended_at")}, ensure_ascii=False))
        print("media:", json.dumps(doc.get("media", {}).get("hls", {}), ensure_ascii=False)[:600])
        check("có media/hls/master.m3u8", f"{db_prefix}media/hls/master.m3u8" in keys)
        print("số object:", len(keys), "| đoạn .ts:", sum(k.endswith(".ts") for k in keys))
    st["recording_prefix"] = db_prefix
    st["bucket"] = bucket
    save(st)


def ffmpeg_task():
    """S1.11: chạy task ffmpeg trên Fargate với bản ghi thật."""
    st = load()
    cf = sess.client("cloudformation")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName="SyncStream-dev-Pipeline")["Stacks"][0]["Outputs"]}
    ecs = sess.client("ecs")
    t0 = time.time()
    r = ecs.run_task(cluster=outs["ClusterName"], taskDefinition=outs["FfmpegTaskDefinition"], launchType="FARGATE",
                     networkConfiguration={"awsvpcConfiguration": {"subnets": outs["FfmpegSubnets"].split(","),
                                                                   "securityGroups": [outs["AppSgId"]], "assignPublicIp": "DISABLED"}},
                     overrides={"containerOverrides": [{"name": "ffmpeg", "environment": [
                         {"name": "RECORDINGS_BUCKET", "value": st["bucket"]},
                         {"name": "RECORDING_PREFIX", "value": st["recording_prefix"]},
                         {"name": "SESSION_ID", "value": st["session_id"]}]}]})
    arn = r["tasks"][0]["taskArn"]
    ecs.get_waiter("tasks_stopped").wait(cluster=outs["ClusterName"], tasks=[arn], WaiterConfig={"Delay": 10, "MaxAttempts": 60})
    task = ecs.describe_tasks(cluster=outs["ClusterName"], tasks=[arn])["tasks"][0]
    code = task["containers"][0].get("exitCode")
    check("task ffmpeg exit 0", code == 0, f"exit={code} {time.time() - t0:.0f}s {task.get('stoppedReason')}")
    head = sess.client("s3").head_object(Bucket=st["bucket"], Key=f"derived/{st['session_id']}/audio.m4a")
    check("có derived/{id}/audio.m4a", head["ContentLength"] > 1000, head["ContentLength"])
    logs = sess.client("logs")
    group = [g["logGroupName"] for g in logs.describe_log_groups(logGroupNamePrefix="SyncStream-dev-Pipeline")["logGroups"] if "Ffmpeg" in g["logGroupName"]]
    if group:
        ev = logs.filter_log_events(logGroupName=group[0], logStreamNames=[f"ffmpeg/ffmpeg/{arn.rsplit('/', 1)[1]}"])["events"]
        for e in ev[-3:]:
            print("log:", e["message"])


def cleanup():
    st = load()
    for who, u in st.get("users", {}).items():
        try:
            idp.admin_delete_user(UserPoolId=POOL, Username=u["email"])
            print("deleted user", who)
        except idp.exceptions.UserNotFoundException:
            pass
    st.pop("users", None)  # không để setup lần sau tưởng tài khoản cũ còn tồn tại
    save(st)


def main():
    stage = sys.argv[1]
    globals()[stage]()
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)}/{len(results)} PASS")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
