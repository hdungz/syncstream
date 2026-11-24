"""NFR-07: k6 200 người dùng ảo trong 5 phút, kèm theo dõi co giãn API (SRS 4; E2(d) nếu có --kill-at).

  uv run --with "boto3[crt]" python scripts/k6_run.py run [--vus 200] [--users 10] [--kill-at 150]
  uv run --with "boto3[crt]" python scripts/k6_run.py cleanup

run:
  1. Tạo --users tài khoản học sinh thử (mật khẩu ngẫu nhiên, chỉ nằm trong scripts/out/k6-state.json, không in ra),
     dùng giáo viên thử của scripts/e2e_dev.py tạo lớp và buổi, học sinh ghi danh.
  2. Phát bằng ffmpeg cho buổi đó suốt lúc chạy (buổi phải LIVE thì mới lấy được token xem).
  3. Chạy k6 bằng Docker (grafana/k6, không cần cài k6). 200 người dùng ảo dùng chung --users token.
  4. Trong lúc chạy, cứ 15 giây ghi số task API (desired/running); --kill-at N dừng một task API ở giây N (E2(d)).
  5. Giáo viên kết thúc buổi; lấy metric ALB (p95, 5xx) và CPU ECS trong khoảng chạy từ CloudWatch.
  Kết quả: scripts/out/k6-summary.json (k6), scripts/out/k6-report.json (metric AWS, số task theo thời gian).
cleanup: xóa tài khoản học sinh thử của k6. Lớp và buổi còn lại trong RDS nhưng không ai thấy.

Chi phí: IVS input khoảng 7 phút (0,02 USD), Transcribe bản ghi 7 phút (0,04 USD), thêm task API nếu co giãn.
"""

import argparse
import json
import pathlib
import secrets
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import e2e_dev as e2e  # noqa: E402
from exp_common import OUT, Env, load, save  # noqa: E402

STATE = "k6-state.json"


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def _users(n):
    st = load(STATE) or {"users": []}
    idp = e2e.idp
    tag = secrets.token_hex(3)
    while len(st["users"]) < n:
        email = f"ss-k6-student{len(st['users']) + 1:02d}-{tag}@example.com"
        pw = "Aa1" + secrets.token_urlsafe(18)
        idp.admin_create_user(UserPoolId=e2e.POOL, Username=email, MessageAction="SUPPRESS",
                              UserAttributes=[{"Name": "email", "Value": email},
                                              {"Name": "email_verified", "Value": "true"},
                                              {"Name": "name", "Value": f"Học sinh k6 {len(st['users']) + 1}"}])
        idp.admin_set_user_password(UserPoolId=e2e.POOL, Username=email, Password=pw, Permanent=True)
        st["users"].append({"email": email, "pw": pw})
        save(STATE, st)
        (OUT / STATE).chmod(0o600)
    return st


def _token(user):
    r = e2e.idp.initiate_auth(ClientId=e2e.CLIENT, AuthFlow="USER_PASSWORD_AUTH",
                              AuthParameters={"USERNAME": user["email"], "PASSWORD": user["pw"]})
    return r["AuthenticationResult"]["AccessToken"]


def _alb_dimension(env: Env):
    svc = env.client("ecs").describe_services(cluster=env.cluster, services=[env.api_service])["services"][0]
    tg = svc["loadBalancers"][0]["targetGroupArn"]
    lb = env.client("elbv2").describe_target_groups(TargetGroupArns=[tg])["TargetGroups"][0]["LoadBalancerArns"][0]
    return lb.split(":loadbalancer/")[1], tg.split(":")[-1]


def run(env: Env, args):
    st_e2e = e2e.load()
    if not st_e2e.get("users"):
        sys.exit("Chưa có giáo viên thử: chạy scripts/e2e_dev.py setup trước")
    st = _users(args.users)
    teacher = e2e.token_for(st_e2e, "teacher")
    code, cls = e2e.http("POST", "/api/classes", teacher, {"name": "NFR-07 k6"})
    code, ses = e2e.http("POST", f"/api/classes/{cls['id']}/sessions", teacher,
                         {"title": "NFR-07 cả lớp vào cùng lúc", "scheduled_at": datetime.now(UTC).isoformat()})
    sid = ses["id"]
    tokens = [_token(u) for u in st["users"]]
    for tok in tokens:
        e2e.http("POST", "/api/classes/join", tok, {"join_code": cls["join_code"]})
    st.update(class_id=cls["id"], session_id=sid)
    save(STATE, st)
    b = e2e.http("GET", f"/api/sessions/{sid}/broadcast", teacher)[1]
    test_s = (2 + args.hold_min) * 60 + 20
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(test_s + 120), "-c:v", "libx264",
           "-preset", "veryfast", "-b:v", "1500k", "-g", "60", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
           "-ar", "48000", "-f", "flv", b["ingest_endpoint"] + b["stream_key"]]
    stream = subprocess.Popen(cmd)
    ecs = env.client("ecs")
    timeline, stop = [], threading.Event()

    def sample():
        t0 = time.time()
        killed = False
        while not stop.is_set():
            svc = ecs.describe_services(cluster=env.cluster, services=[env.api_service])["services"][0]
            timeline.append({"t": round(time.time() - t0), "desired": svc["desiredCount"],
                             "running": svc["runningCount"], "pending": svc["pendingCount"]})
            if args.kill_at and not killed and time.time() - t0 >= args.kill_at:
                tasks = ecs.list_tasks(cluster=env.cluster, serviceName=env.api_service,
                                       desiredStatus="RUNNING")["taskArns"]
                if tasks:
                    ecs.stop_task(cluster=env.cluster, task=tasks[0], reason="E2(d) kill task API trong luc k6")
                    timeline.append({"t": round(time.time() - t0), "event": f"đã dừng task {tasks[0].rsplit('/', 1)[1]}"})
                    log(f"E2(d): đã dừng task API {tasks[0].rsplit('/', 1)[1]}")
                killed = True
            stop.wait(15)

    try:
        t0 = time.time()
        while time.time() - t0 < 90:
            if e2e.http("GET", f"/api/sessions/{sid}/status", tokens[0])[1].get("session_status") == "LIVE":
                break
            time.sleep(3)
        else:
            sys.exit("Buổi không chuyển LIVE sau 90 giây")
        log(f"Buổi {sid} đang LIVE; chạy k6 {args.vus} người dùng ảo, 5 phút")
        OUT.mkdir(exist_ok=True)
        start = datetime.now(UTC)
        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
        k6 = subprocess.run(
            ["docker", "run", "--rm", "-v", f"{pathlib.Path(__file__).parent / 'k6'}:/scripts:ro",
             "-v", f"{OUT}:/out", "-e", f"BASE={e2e.BASE}", "-e", f"SESSION_ID={sid}", "-e", f"VUS={args.vus}", "-e", f"HOLD={args.hold_min}m",
             "-e", f"TOKENS={json.dumps(tokens)}", "grafana/k6:0.54.0", "run",
             "--summary-export=/out/k6-summary.json", "/scripts/nfr07.js"])
        end = datetime.now(UTC)
        if args.observe_min:
            log(f"Theo dõi số task API thêm {args.observe_min} phút sau tải (scale-in)")
            stop.wait(args.observe_min * 60)
        stop.set()
        sampler.join()
    finally:
        stream.terminate()
        stream.wait()
        code, _ = e2e.http("POST", f"/api/sessions/{sid}/end", e2e.token_for(st_e2e, "teacher"))
        log(f"Giáo viên kết thúc buổi: {code}")

    lb_dim, tg_dim = _alb_dimension(env)
    cw = env.client("cloudwatch")
    period = 60
    q = []
    for qid, ns, metric, dims, stat in [
        ("p95", "AWS/ApplicationELB", "TargetResponseTime", [("LoadBalancer", lb_dim)], "p95"),
        ("requests", "AWS/ApplicationELB", "RequestCount", [("LoadBalancer", lb_dim)], "Sum"),
        ("target5xx", "AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", [("LoadBalancer", lb_dim)], "Sum"),
        ("elb5xx", "AWS/ApplicationELB", "HTTPCode_ELB_5XX_Count", [("LoadBalancer", lb_dim)], "Sum"),
        ("healthy", "AWS/ApplicationELB", "HealthyHostCount", [("LoadBalancer", lb_dim), ("TargetGroup", tg_dim)],
         "Minimum"),
        ("cpu", "AWS/ECS", "CPUUtilization", [("ClusterName", env.cluster), ("ServiceName", env.api_service)], "Average"),
    ]:
        q.append({"Id": qid, "MetricStat": {"Metric": {"Namespace": ns, "MetricName": metric,
                                                        "Dimensions": [{"Name": k, "Value": v} for k, v in dims]},
                                             "Period": period, "Stat": stat}})
    time.sleep(30 if args.observe_min else 90)  # metric ALB/ECS về CloudWatch chậm khoảng 1 phút
    data = cw.get_metric_data(MetricDataQueries=q, StartTime=start - timedelta(minutes=1),
                              EndTime=end + timedelta(minutes=2))["MetricDataResults"]
    metrics = {d["Id"]: [{"t": t.isoformat(), "v": round(v, 4)} for t, v in sorted(zip(d["Timestamps"], d["Values"]))]
               for d in data}
    summary = load("k6-summary.json") or {}
    m = summary.get("metrics", {})
    report = {
        "session_id": sid, "vus": args.vus, "users": len(tokens), "start": start, "end": end,
        "k6_exit": k6.returncode,
        "k6": {"http_req_duration": m.get("http_req_duration"), "http_req_failed": m.get("http_req_failed"),
               "http_reqs": m.get("http_reqs"), "status_ms": m.get("syncstream_status_ms"),
               "playback_ms": m.get("syncstream_playback_ms"), "chat_token_ms": m.get("syncstream_chat_token_ms")},
        "ecs_timeline": timeline, "cloudwatch": metrics,
        "targets": {"p95_ms": 500, "error_rate": 0.01, "tasks": "1-3 theo CPU 60%"},
    }
    save("k6-report.json", report)
    dur = (m.get("http_req_duration") or {})
    fail = (m.get("http_req_failed") or {})
    log(f"k6 exit {k6.returncode}; p95 {dur.get('p(95)')} ms; tỉ lệ lỗi {fail.get('value')}; "
        f"task API lớn nhất {max((x.get('running', 0) for x in timeline), default='?')}")
    log("Báo cáo: scripts/out/k6-summary.json, scripts/out/k6-report.json")


def cleanup(env: Env, args):
    st = load(STATE) or {"users": []}
    for u in st["users"]:
        try:
            e2e.idp.admin_delete_user(UserPoolId=e2e.POOL, Username=u["email"])
        except e2e.idp.exceptions.UserNotFoundException:
            pass
    log(f"Đã xóa {len(st['users'])} tài khoản học sinh thử của k6")
    (OUT / STATE).unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run", "cleanup"])
    ap.add_argument("--vus", type=int, default=200)
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--hold-min", type=int, default=3, help="số phút giữ đủ --vus (mặc định 3: tổng 5 phút)")
    ap.add_argument("--observe-min", type=int, default=0, help="theo dõi số task thêm N phút sau tải")
    ap.add_argument("--kill-at", type=int, default=0, help="giây thứ N dừng một task API (E2(d)); 0 = không")
    args = ap.parse_args()
    env = Env()
    log(f"Tài khoản {env.account}, stage {env.stage}")
    {"run": run, "cleanup": cleanup}[args.cmd](env, args)


if __name__ == "__main__":
    main()
