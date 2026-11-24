"""Thực nghiệm E2: phục hồi lỗi (SRS 8.1; FR-14, NFR-07, NFR-08, NFR-09, NFR-10, NFR-15).

  uv run --with "boto3[crt]" python scripts/e2_faults.py <lệnh> [tùy chọn]

(a) Làm hỏng từng bước rồi Redrive. Mỗi "ca" là một buổi giả (như E1) nhận sự kiện Recording End giả lập:
  inject --kind broken   HLS hỏng (đoạn .ts là rác) -> ffmpeg thoát lỗi, execution FAILED ở EXTRACT_AUDIO
  inject --kind silent   HLS 4 giây im lặng -> xem bước nào báo lỗi (Transcribe/LLM không có lời để xử lý)
  inject --kind good     bản ghi tốt (test-recordings/e1/rec-01), dùng cho (b) và cho ca LLM sai
  wait --case N          chờ execution của ca kết thúc; in trạng thái, failed_step trong RDS
  fix-hls --case N       thay HLS hỏng của ca bằng bản ghi tốt (sửa nguyên nhân)
  redrive --case N       Redrive execution FAILED, chờ kết quả, in thời gian từ Redrive tới READY
  Ca "API key LLM sai": từ 13/11 LLM là Bedrock (không còn API key), tương đương là model sai. Deploy Pipeline với
  SYNCSTREAM_LLM_MODEL=<id sai> (cần duyệt diff), inject --kind good, wait (FAILED ở SUMMARIZE), deploy lại model
  đúng, rồi redrive. Script không tự đổi cấu hình hạ tầng.
(b) dup --case N [--times 3]   gửi lặp sự kiện Recording End; counts in số execution, job Transcribe, đoạn, chương
    counts --case N             đếm để so trước/sau (NFR-09)
(c) rule-off                    tắt rule IVS thật, phát 2 phút bằng ffmpeg qua API (tài khoản thử của e2e_dev.py),
                                giáo viên kết thúc, chờ reconciler khởi động pipeline; luôn bật lại rule ở cuối
(d) kill-api                    dừng một task API (chạy trong lúc k6 đang chạy), đo thời gian service hồi phục
    cleanup                     xóa buổi, lớp và dữ liệu thử của E2 (giữ lịch sử execution làm bằng chứng)

Kết quả ghi vào scripts/out/e2-state.json và e2-log.jsonl (mỗi bước một dòng có giờ).
"""

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime

from exp_common import OUT, Env, load, save

STATE = "e2-state.json"
GOOD = "test-recordings/e1/rec-01/"
E2_ROOT = "test-recordings/e2"


def log(msg, **kw):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}" + (f" {json.dumps(kw, ensure_ascii=False, default=str)}"
                                                              if kw else ""), flush=True)
    OUT.mkdir(exist_ok=True)
    with (OUT / "e2-log.jsonl").open("a") as f:
        f.write(json.dumps({"at": datetime.now(UTC).isoformat(), "msg": msg, **kw}, ensure_ascii=False, default=str) + "\n")


def state():
    return load(STATE) or {"class_id": None, "cases": []}


def case_of(st, n):
    if n is None:
        n = len(st["cases"])
    if not 1 <= n <= len(st["cases"]):
        sys.exit(f"Không có ca {n}; có {len(st['cases'])} ca")
    return st["cases"][n - 1]


# ---------------------------------------------------------------- (a) inject
def _upload_dir(s3, bucket, local: pathlib.Path, prefix: str):
    for path in local.rglob("*"):
        if path.is_file():
            ctype = "application/x-mpegURL" if path.suffix == ".m3u8" else "video/MP2T"
            s3.upload_file(str(path), bucket, prefix + str(path.relative_to(local)), ExtraArgs={"ContentType": ctype})


def _make_hls(env: Env, kind: str, prefix: str):
    s3 = env.client("s3")
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp)
        (d / "master.m3u8").write_text("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\n"
                                       "360p30/playlist.m3u8\n")
        (d / "360p30").mkdir()
        if kind == "broken":
            (d / "360p30" / "playlist.m3u8").write_text(
                "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n#EXTINF:10.0,\n0.ts\n#EXTINF:10.0,\n1.ts\n"
                "#EXT-X-ENDLIST\n")
            for i in range(2):
                (d / "360p30" / f"{i}.ts").write_bytes(b"E2 fault injection: not an MPEG-TS segment\n" * 400)
        else:  # silent
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                            "-f", "lavfi", "-i", "color=black:s=640x360:r=30",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "4",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                            "-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod",
                            "-hls_segment_filename", str(d / "360p30" / "%d.ts"), str(d / "360p30" / "playlist.m3u8")],
                           check=True)
        _upload_dir(s3, env.bucket, d, prefix + "media/hls/")


def _ensure_class(env: Env, st):
    if st["class_id"]:
        return st["class_id"]
    cid = str(uuid.uuid4())
    env.run_sql([("""INSERT INTO classes (id, name, join_code, created_by_sub, created_at)
                     VALUES (:id, 'E2 phục hồi lỗi', :code, 'e2-experiment', now())""",
                  {"id": cid, "code": f"E2{uuid.uuid4().hex[:8].upper()}"})])
    st["class_id"] = cid
    save(STATE, st)
    return cid


def _fire(env: Env, case, times=1):
    """Gửi sự kiện Recording End giả lập; times > 1 thì gửi trùng cùng một lúc (một lời gọi PutEvents)."""
    rules = env.client("events").list_rules(NamePrefix=f"syncstream-{env.stage}-test-ivs-events")["Rules"]
    if not rules or rules[0]["State"] != "ENABLED":
        sys.exit(f"Chưa có rule syncstream-{env.stage}-test-ivs-events (xem đầu scripts/e1_burst.py)")
    detail = {"channel_name": "ss-e2", "stream_id": "st-e2", "recording_status": "Recording End",
              "recording_status_reason": "", "recording_s3_bucket_name": env.bucket,
              "recording_s3_key_prefix": case["prefix"].rstrip("/"), "recording_duration_ms": 600000,
              "recording_session_id": "e2" + case["session_id"][:8]}
    now = datetime.now(UTC)
    entry = {"Source": "syncstream.test", "DetailType": "IVS Recording State Change", "Resources": [case["arn"]],
             "Detail": json.dumps(detail), "Time": now}
    res = env.client("events").put_events(Entries=[entry] * times)
    if res["FailedEntryCount"]:
        log("PutEvents lỗi", entries=res["Entries"])
    return now.isoformat()


def inject(env: Env, args):
    st = state()
    cid = _ensure_class(env, st)
    sid = str(uuid.uuid4())
    if args.kind == "good":
        prefix = GOOD
        if "Contents" not in env.client("s3").list_objects_v2(Bucket=env.bucket, Prefix=GOOD, MaxKeys=1):
            sys.exit(f"Chưa có {GOOD}: chạy scripts/e1_burst.py prepare trước")
    else:
        prefix = f"{E2_ROOT}/{args.kind}-{sid[:8]}/"
        _make_hls(env, args.kind, prefix)
    arn = env.channel_arn("E2" + uuid.uuid4().hex[:10])
    env.run_sql([("""INSERT INTO sessions (id, class_id, title, scheduled_at, session_status, live_at, ended_at,
                                           channel_arn, created_at, updated_at)
                     VALUES (:id, :cid, :title, now() - interval '15 minutes', 'ENDED', now() - interval '12 minutes',
                             now(), :arn, now(), now())""",
                  {"id": sid, "cid": cid, "title": f"E2 ca {args.kind}", "arn": arn})])
    case = {"n": len(st["cases"]) + 1, "kind": args.kind, "session_id": sid, "arn": arn, "prefix": prefix}
    st["cases"].append(case)
    save(STATE, st)
    case["fired_at"] = _fire(env, case)
    save(STATE, st)
    log(f"Ca {case['n']} ({args.kind}) đã gửi sự kiện", session_id=sid, prefix=prefix)


# ---------------------------------------------------------------- wait / fix / redrive
def _db_row(env: Env, sid):
    rows = env.run_sql([("""SELECT s.session_status, s.recording_status, s.processing_status, s.failed_step,
                                   left(s.failure_reason, 300) AS failure_reason, s.processing_started_at,
                                   s.ready_at, s.failed_at,
                                   (SELECT count(*) FROM transcript_chunks c WHERE c.session_id = s.id) AS chunks,
                                   (SELECT count(*) FROM chapters h WHERE h.session_id = s.id) AS chapters,
                                   (SELECT count(*) FROM session_recordings r WHERE r.session_id = s.id) AS fragments
                            FROM sessions s WHERE s.id = :id""", {"id": sid})])[0]
    return rows[0] if rows else None


def _wait_execution(env: Env, arn, timeout_s=3600, redrive_count=None):
    sfn = env.client("stepfunctions")
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            d = sfn.describe_execution(executionArn=arn)
        except sfn.exceptions.ExecutionDoesNotExist:
            d = None
        if d and d["status"] != "RUNNING" and (redrive_count is None or d.get("redriveCount", 0) >= redrive_count):
            return d
        time.sleep(15)
    return None


def _failed_state(env: Env, arn):
    events = env.client("stepfunctions").get_execution_history(executionArn=arn, reverseOrder=True,
                                                               maxResults=200)["events"]
    for e in events:
        if e["type"].endswith("StateEntered"):
            return e["stateEnteredEventDetails"]["name"]
    return None


def wait(env: Env, args):
    st = state()
    case = case_of(st, args.case)
    arn = env.execution_arn(case["session_id"])
    d = _wait_execution(env, arn, redrive_count=case.get("redrives"))
    if not d:
        sys.exit("Hết giờ chờ execution")
    stop = d.get("stopDate")
    info = {"status": d["status"], "start": d["startDate"], "stop": stop,
            "execution_s": (stop - d["startDate"]).total_seconds() if stop else None,
            "redrive_count": d.get("redriveCount", 0), "error": d.get("error"), "cause": (d.get("cause") or "")[:300]}
    if d["status"] == "FAILED":
        info["failed_state"] = _failed_state(env, arn)
    time.sleep(10)  # status-sync cập nhật RDS sau sự kiện trạng thái execution
    info["db"] = _db_row(env, case["session_id"])
    case.setdefault("results", []).append(info)
    save(STATE, st)
    log(f"Ca {case['n']} kết thúc", **info)


def fix_hls(env: Env, args):
    st = state()
    case = case_of(st, args.case)
    if not case["prefix"].startswith(E2_ROOT):
        sys.exit("Ca này không dùng HLS do E2 tạo")
    s3 = env.client("s3")
    old = [{"Key": o["Key"]} for o in s3.list_objects_v2(Bucket=env.bucket, Prefix=case["prefix"]).get("Contents", [])]
    if old:
        s3.delete_objects(Bucket=env.bucket, Delete={"Objects": old, "Quiet": True})
    n = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=env.bucket, Prefix=GOOD):
        for o in page.get("Contents", []):
            s3.copy_object(Bucket=env.bucket, Key=case["prefix"] + o["Key"][len(GOOD):],
                           CopySource={"Bucket": env.bucket, "Key": o["Key"]})
            n += 1
    case["fixed_at"] = datetime.now(UTC).isoformat()
    save(STATE, st)
    log(f"Ca {case['n']}: đã thay HLS hỏng bằng {GOOD} ({n} object)")


def redrive(env: Env, args):
    st = state()
    case = case_of(st, args.case)
    arn = env.execution_arn(case["session_id"])
    sfn = env.client("stepfunctions")
    before = sfn.describe_execution(executionArn=arn)
    if before["status"] != "FAILED":
        sys.exit(f"Execution đang {before['status']}, chỉ Redrive được khi FAILED")
    t0 = datetime.now(UTC)
    sfn.redrive_execution(executionArn=arn)
    case["redrives"] = before.get("redriveCount", 0) + 1
    save(STATE, st)
    log(f"Ca {case['n']}: đã Redrive, chờ kết quả")
    d = _wait_execution(env, arn, redrive_count=case["redrives"])
    time.sleep(10)
    info = {"status": d["status"] if d else "TIMEOUT", "redrive_at": t0,
            "redrive_to_end_s": (d["stopDate"] - t0).total_seconds() if d and d.get("stopDate") else None,
            "redrive_count": d.get("redriveCount") if d else None, "db": _db_row(env, case["session_id"])}
    case.setdefault("results", []).append(info)
    save(STATE, st)
    log(f"Ca {case['n']} sau Redrive", **info)


# ---------------------------------------------------------------- (b) duplicates
def counts(env: Env, args, label="counts"):
    st = state()
    case = case_of(st, args.case)
    sid = case["session_id"]
    sfn = env.client("stepfunctions")
    names = []
    for page in sfn.get_paginator("list_executions").paginate(stateMachineArn=env.state_machine_arn):
        names += [e["name"] for e in page["executions"] if sid in e["name"]]
    jobs = env.client("transcribe").list_transcription_jobs(JobNameContains=sid)["TranscriptionJobSummaries"]
    d = None
    try:
        d = sfn.describe_execution(executionArn=env.execution_arn(sid))
    except sfn.exceptions.ExecutionDoesNotExist:
        pass
    info = {"label": label, "executions": names, "execution_status": d and d["status"],
            "redrive_count": d and d.get("redriveCount", 0), "transcribe_jobs": [j["TranscriptionJobName"] for j in jobs],
            "db": _db_row(env, sid)}
    case.setdefault("counts", []).append(info)
    save(STATE, st)
    log(f"Ca {case['n']} {label}", **info)
    return info


def dup(env: Env, args):
    st = state()
    case = case_of(st, args.case)
    counts(env, args, "trước khi gửi trùng")
    fired = _fire(env, case, times=args.times)
    log(f"Ca {case['n']}: đã gửi {args.times} sự kiện Recording End giống nhau", at=fired)
    time.sleep(60)
    counts(env, args, f"sau khi gửi trùng {args.times} lần")


# ---------------------------------------------------------------- (c) rule off
def rule_off(env: Env, args):
    sys.path.insert(0, str(pathlib.Path(__file__).parent))
    import e2e_dev as e2e  # dùng tài khoản thử, API và ffmpeg như test đầu-cuối

    st_e2e = e2e.load()
    if not st_e2e.get("users"):
        sys.exit("Chưa có tài khoản thử: chạy scripts/e2e_dev.py setup trước")
    events = env.client("events")
    rule = f"syncstream-{env.stage}-ivs-events"
    t = e2e.token_for(st_e2e, "teacher")
    code, cls = e2e.http("POST", "/api/classes", t, {"name": "E2c tắt rule IVS"})
    code, ses = e2e.http("POST", f"/api/classes/{cls['id']}/sessions", t,
                         {"title": "E2c thiếu sự kiện IVS", "scheduled_at": datetime.now(UTC).isoformat()})
    sid = ses["id"]
    b = e2e.http("GET", f"/api/sessions/{sid}/broadcast", t)[1]
    st = state()
    st["rule_off"] = {"class_id": cls["id"], "session_id": sid}
    save(STATE, st)
    log("E2c: tắt rule IVS", rule=rule, session_id=sid)
    events.disable_rule(Name=rule)
    try:
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
               "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(args.stream_s),
               "-c:v", "libx264", "-preset", "veryfast", "-b:v", "1500k", "-g", "60", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-f", "flv", b["ingest_endpoint"] + b["stream_key"]]
        log(f"E2c: phát {args.stream_s} giây bằng ffmpeg")
        subprocess.run(cmd, check=False)
        t = e2e.token_for(st_e2e, "teacher")
        code, body = e2e.http("POST", f"/api/sessions/{sid}/end", t)
        ended = datetime.now(UTC)
        st["rule_off"]["ended_at"] = ended.isoformat()
        save(STATE, st)
        log("E2c: giáo viên kết thúc buổi", code=code, status=body)
        seen, t0 = {}, time.time()
        while time.time() - t0 < args.timeout_min * 60:
            t = e2e.token_for(st_e2e, "teacher") if time.time() - t0 > 3000 else t
            cur = e2e.http("GET", f"/api/sessions/{sid}/status", t)[1]
            for k in ("session_status", "recording_status", "processing_status"):
                key = f"{k}={cur.get(k)}"
                if key not in seen:
                    seen[key] = round(time.time() - t0)
                    log("E2c: trạng thái mới", **{key: f"{seen[key]} s sau khi kết thúc"})
            if cur.get("processing_status") in ("PROCESSING", "READY", "FAILED"):
                break
            time.sleep(15)
        st["rule_off"]["seen_s"] = seen
        save(STATE, st)
        ok = any(k.startswith("processing_status=") and not k.endswith("NOT_STARTED") for k in seen)
        log("E2c kết quả", pipeline_started=ok, seconds=seen, target_s=1200)
    finally:
        events.enable_rule(Name=rule)
        log("E2c: đã bật lại rule", rule=rule,
            state=events.describe_rule(Name=rule)["State"])


# ---------------------------------------------------------------- (d) kill api
def kill_api(env: Env, args):
    ecs = env.client("ecs")
    tasks = ecs.list_tasks(cluster=env.cluster, serviceName=env.api_service, desiredStatus="RUNNING")["taskArns"]
    if not tasks:
        sys.exit("Không có task API nào đang chạy")
    victim = tasks[0]
    t0 = time.time()
    ecs.stop_task(cluster=env.cluster, task=victim, reason="E2(d) thuc nghiem kill task API")
    log("E2d: đã dừng task API", task=victim, running_before=len(tasks))
    import urllib.request
    first_ok, samples = None, []
    while time.time() - t0 < args.timeout_min * 60:
        try:
            with urllib.request.urlopen(args.health_url, timeout=5) as r:
                code = r.status
        except Exception as exc:  # noqa: BLE001 - lỗi mạng hay 5xx đều là chưa phục hồi
            code = getattr(exc, "code", "error")
        svc = ecs.describe_services(cluster=env.cluster, services=[env.api_service])["services"][0]
        samples.append({"t": round(time.time() - t0, 1), "healthz": code, "running": svc["runningCount"]})
        if code == 200 and first_ok is None and time.time() - t0 > 5:
            first_ok = time.time() - t0
        if svc["runningCount"] >= svc["desiredCount"] and code == 200 and \
                victim not in ecs.list_tasks(cluster=env.cluster, serviceName=env.api_service)["taskArns"]:
            break
        time.sleep(5)
    errors = [s for s in samples if s["healthz"] != 200]
    st = state()
    st["kill_api"] = {"victim": victim, "recovered_s": round(time.time() - t0, 1), "samples": samples}
    save(STATE, st)
    log("E2d kết quả", recovered_s=round(time.time() - t0, 1), healthz_errors=len(errors), samples=len(samples))


# ---------------------------------------------------------------- cleanup
def cleanup(env: Env, args):
    st = state()
    ids = [c["session_id"] for c in st["cases"]]
    stmts = []
    if ids:
        stmts.append(("DELETE FROM sessions WHERE id = ANY(CAST(:ids AS uuid[]))", {"ids": "{" + ",".join(ids) + "}"}))
    if st.get("class_id"):
        stmts.append(("DELETE FROM classes WHERE id = :cid", {"cid": st["class_id"]}))
    if stmts:
        env.run_sql(stmts)
    s3 = env.client("s3")
    keys = []
    for prefix in [f"derived/{i}/" for i in ids] + [E2_ROOT + "/"]:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=env.bucket, Prefix=prefix):
            keys += [{"Key": o["Key"]} for o in page.get("Contents", [])]
    for i in range(0, len(keys), 1000):
        s3.delete_objects(Bucket=env.bucket, Delete={"Objects": keys[i:i + 1000], "Quiet": True})
    tr = env.client("transcribe")
    for sid in ids:
        try:
            tr.delete_transcription_job(TranscriptionJobName=f"ss-{sid}")
        except tr.exceptions.BadRequestException:
            pass
    log(f"Đã xóa {len(ids)} buổi E2, {len(keys)} object S3. Buổi E2c tạo qua API: xóa cùng tài khoản thử "
        "(scripts/e2e_dev.py cleanup); lớp và buổi còn trong RDS nhưng không ai thấy.")
    archived = OUT / f"e2-state-{datetime.now().strftime('%m%d-%H%M')}.json"
    (OUT / STATE).rename(archived)
    log(f"Lưu kết quả cũ: {archived}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["inject", "wait", "fix-hls", "redrive", "dup", "counts", "rule-off", "kill-api",
                                    "cleanup"])
    ap.add_argument("--kind", choices=["broken", "silent", "good"], default="broken")
    ap.add_argument("--case", type=int, help="số thứ tự ca (mặc định ca mới nhất)")
    ap.add_argument("--times", type=int, default=3)
    ap.add_argument("--stream-s", type=int, default=120)
    ap.add_argument("--timeout-min", type=int, default=30)
    ap.add_argument("--health-url", default="https://dq0e5fo2btoub.cloudfront.net/healthz")
    args = ap.parse_args()
    env = Env()
    log(f"Tài khoản {env.account}, stage {env.stage}")
    {"inject": inject, "wait": wait, "fix-hls": fix_hls, "redrive": redrive, "dup": dup, "counts": counts,
     "rule-off": rule_off, "kill-api": kill_api, "cleanup": cleanup}[args.cmd](env, args)


if __name__ == "__main__":
    main()
