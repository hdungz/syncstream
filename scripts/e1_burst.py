"""Thực nghiệm E1: burst xử lý cuối tiết và co giãn (SRS 8.1; NFR-04, NFR-06, NFR-15, NFR-16).

  uv run --with "boto3[crt]" python scripts/e1_burst.py <bước> [tùy chọn]

Các bước (chạy lần lượt; `run` = seed + fire + watch + report):
  prepare   Cắt bản ghi thật dài nhất trong ivs/ thành N bản HLS 10 phút ở test-recordings/e1/rec-XX/
            (chép phía server, không tải về máy). Chỉ cần chạy một lần.
  seed      Tạo một lớp và N buổi ENDED trong RDS với kênh giả (không gọi IVS CreateChannel, SRS 8.1).
  fire      Gửi N sự kiện "Recording End" giả lập (source syncstream.test) qua EventBridge PutEvents,
            rải đều trong --window-s giây (mặc định 300 = 5 phút).
  watch     Chờ mọi execution ss-{session_id} kết thúc, in tiến độ mỗi 30 giây.
  report    Thời gian từng bước, tổng thời gian p50/p95, retry/throttle, số task ffmpeg đồng thời theo thời
            gian, thời gian chờ task chạy, chi phí ước tính. Ghi scripts/out/e1-<run>-report.{json,md}.
  cleanup   Xóa buổi và lớp E1 trong RDS, derived/{session_id}/ trên S3, job Transcribe còn sót.
            Giữ test-recordings/ để chạy lặp; thêm --recordings để xóa luôn.

Điều kiện: môi trường đang bật (scripts/aws-resume.sh); rule nhận source syncstream.test đã có (stage test,
hoặc dev deploy với SYNCSTREAM_E1_TEST_EVENTS=1). Script kiểm rule trước khi gửi.

Chi phí mỗi lượt 20 bản x 10 phút (đơn giá S0.09): Transcribe khoảng 1,2 USD, Fargate ffmpeg dưới 0,05 USD,
Bedrock vài cent. Các lượt chạy phân biệt bằng --run (mặc định thời điểm seed).
"""

import argparse
import concurrent.futures as cf
import json
import re
import sys
import time
import uuid
from datetime import UTC, datetime

from exp_common import Env, load, percentile, save

TEST_ROOT = "test-recordings/e1"
SOURCE = "syncstream.test"
DETAIL_TYPE = "IVS Recording State Change"
# Đơn giá ap-south-1 (docs/s0.07-s0.08-s0.09-quota-redrive-gia.md, mục S0.09)
PRICE_TRANSCRIBE_S = 0.0001
PRICE_FARGATE_ARM_VCPU_H = 0.02383
PRICE_FARGATE_ARM_GB_H = 0.00261
PRICE_SFN_TRANSITION = 0.0000285
FFMPEG_VCPU, FFMPEG_GB = 1, 2


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- prepare
def _read(s3, bucket, key) -> str:
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()


def _longest_recording(env: Env, s3, bucket: str) -> tuple[str, float]:
    best = (None, 0.0)
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="ivs/"):
        for obj in page.get("Contents", []):
            if not obj["Key"].endswith("/events/recording-ended.json"):
                continue
            meta = json.loads(_read(s3, bucket, obj["Key"]))
            duration = (meta.get("media", {}).get("hls", {}).get("duration_ms") or 0) / 1000
            if duration > best[1]:
                best = (obj["Key"][: -len("events/recording-ended.json")], duration)
    if not best[0]:
        sys.exit("Không tìm thấy bản ghi nào có events/recording-ended.json dưới ivs/")
    return best


def _parse_media_playlist(text: str):
    """Tách header và danh sách đoạn (các dòng tag đi trước + URI + thời lượng EXTINF)."""
    header, segments, pending = [], [], []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#EXT-X-ENDLIST"):
            continue
        if line.startswith("#"):
            if not segments and not pending and not line.startswith("#EXTINF") \
                    and not line.startswith("#EXT-X-PROGRAM-DATE-TIME"):
                header.append(line)
            else:
                pending.append(line)
            continue
        extinf = next((t for t in pending if t.startswith("#EXTINF:")), "#EXTINF:0,")
        segments.append({"tags": pending, "uri": line, "dur": float(extinf[8:].split(",")[0])})
        pending = []
    return header, segments


def prepare(env: Env, args):
    s3 = env.client("s3")
    src_bucket = args.source_bucket or env.bucket
    if args.source_prefix:
        src, total = args.source_prefix.rstrip("/") + "/", None
    else:
        src, total = _longest_recording(env, s3, src_bucket)
    log(f"Bản ghi nguồn: s3://{src_bucket}/{src} ({total or '?'} giây)")
    hls = src + "media/hls/"
    master = _read(s3, src_bucket, hls + "master.m3u8")
    lines = master.splitlines()
    rendition = next(ln for ln in lines if ln and not ln.startswith("#"))  # rendition đầu tiên
    # master chỉ giữ rendition đầu tiên, để ffmpeg không tìm playlist không được chép
    keep, skip_next = [], False
    for i, ln in enumerate(lines):
        if ln.startswith("#EXT-X-STREAM-INF"):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if nxt != rendition:
                skip_next = True
                continue
        if skip_next:
            skip_next = False
            continue
        keep.append(ln)
    new_master = "\n".join(keep) + "\n"
    rendition_dir = rendition.rsplit("/", 1)[0] + "/" if "/" in rendition else ""
    header, segments = _parse_media_playlist(_read(s3, src_bucket, hls + rendition))
    total_s = sum(s["dur"] for s in segments)
    windows = max(1, int(total_s // args.clip_s))
    log(f"Rendition {rendition}: {len(segments)} đoạn, {total_s:.0f} giây -> {windows} cửa sổ {args.clip_s} giây")
    if total_s < args.clip_s:
        log(f"Cảnh báo: bản ghi ngắn hơn {args.clip_s} giây, mỗi bản E1 chỉ dài {total_s:.0f} giây")

    # Chia đoạn thành các cửa sổ liên tiếp, bản thứ i dùng cửa sổ i % windows (nhiều nội dung khác nhau hơn)
    cuts, start, acc = [], 0, 0.0
    for idx, seg in enumerate(segments):
        acc += seg["dur"]
        if acc >= args.clip_s and len(cuts) < windows:
            cuts.append((start, idx + 1))
            start, acc = idx + 1, 0.0
    if not cuts:
        cuts = [(0, len(segments))]

    copies = []
    for n in range(1, args.count + 1):
        a, b = cuts[(n - 1) % len(cuts)]
        part = segments[a:b]
        dest = f"{TEST_ROOT}/rec-{n:02d}/"
        playlist = "\n".join(header + [t for s in part for t in (*s["tags"], s["uri"])] + ["#EXT-X-ENDLIST"]) + "\n"
        duration_ms = int(sum(s["dur"] for s in part) * 1000)
        s3.put_object(Bucket=env.bucket, Key=dest + "media/hls/master.m3u8", Body=new_master.encode(),
                      ContentType="application/x-mpegURL")
        s3.put_object(Bucket=env.bucket, Key=dest + "media/hls/" + rendition, Body=playlist.encode(),
                      ContentType="application/x-mpegURL")
        s3.put_object(Bucket=env.bucket, Key=dest + "events/recording-ended.json", ContentType="application/json",
                      Body=json.dumps({"version": "v1", "recording_status": "RECORDING_ENDED", "e1_source": src,
                                       "media": {"hls": {"duration_ms": duration_ms, "path": "media/hls",
                                                         "playlist": "master.m3u8"}}}).encode())
        for s in part:
            copies.append((hls + rendition_dir + s["uri"], dest + "media/hls/" + rendition_dir + s["uri"]))
        log(f"  rec-{n:02d}: đoạn {a}-{b - 1}, {duration_ms / 1000:.0f} giây")

    def copy(pair):
        s3.copy_object(Bucket=env.bucket, Key=pair[1], CopySource={"Bucket": src_bucket, "Key": pair[0]})

    with cf.ThreadPoolExecutor(16) as pool:
        list(pool.map(copy, copies))
    log(f"Đã chép {len(copies)} đoạn .ts vào s3://{env.bucket}/{TEST_ROOT}/")


# ---------------------------------------------------------------- seed / fire
def _state(run):
    st = load(f"e1-{run}.json")
    if not st:
        sys.exit(f"Chưa có lượt {run}: chạy seed trước (scripts/out/e1-{run}.json)")
    return st


def _latest_run():
    from exp_common import OUT
    runs = sorted(p.name[3:-5] for p in OUT.glob("e1-*.json") if not p.name.endswith("-report.json"))
    return runs[-1] if runs else None


def seed(env: Env, args) -> str:
    s3 = env.client("s3")
    have = {p["Prefix"] for p in s3.list_objects_v2(Bucket=env.bucket, Prefix=TEST_ROOT + "/",
                                                    Delimiter="/").get("CommonPrefixes", [])}
    prefixes = [f"{TEST_ROOT}/rec-{n:02d}/" for n in range(1, args.count + 1)]
    missing = [p for p in prefixes if p not in have]
    if missing:
        sys.exit(f"Thiếu {len(missing)} bản ghi trong test-recordings (vd. {missing[0]}): chạy prepare trước")
    run = args.run or datetime.now().strftime("%m%d-%H%M")
    class_id = str(uuid.uuid4())
    # ID kênh IVS là 12 ký tự chữ số; dùng đúng định dạng để reconciler xóa kênh nhận ResourceNotFound
    sessions = [{"id": str(uuid.uuid4()), "arn": env.channel_arn("E1" + uuid.uuid4().hex[:10]),
                 "prefix": p, "title": f"E1 {run} buổi {n:02d}"} for n, p in enumerate(prefixes, 1)]
    log(f"Tạo lớp và {len(sessions)} buổi E1 (lượt {run}) bằng ECS task tạm...")
    env.run_sql([
        ("""INSERT INTO classes (id, name, join_code, created_by_sub, created_at)
            VALUES (:id, :name, :code, 'e1-experiment', now())""",
         {"id": class_id, "name": f"E1 burst {run}", "code": f"E1{uuid.uuid4().hex[:8].upper()}"}),
        ("""INSERT INTO sessions (id, class_id, title, scheduled_at, session_status, live_at, ended_at,
                                  channel_arn, created_at, updated_at)
            SELECT (s->>'id')::uuid, :class_id, s->>'title', now() - interval '15 minutes', 'ENDED',
                   now() - interval '12 minutes', now(), s->>'arn', now(), now()
            FROM jsonb_array_elements(CAST(:rows AS jsonb)) AS s""",
         {"class_id": class_id, "rows": json.dumps([{k: s[k] for k in ("id", "arn", "title")} for s in sessions])}),
    ])
    save(f"e1-{run}.json", {"run": run, "stage": env.stage, "class_id": class_id, "sessions": sessions,
                            "seeded_at": datetime.now(UTC).isoformat()})
    log(f"Xong: scripts/out/e1-{run}.json")
    return run


def _check_rule(env: Env):
    rules = env.client("events").list_rules(NamePrefix=f"syncstream-{env.stage}-test-ivs-events")["Rules"]
    if not rules or rules[0]["State"] != "ENABLED":
        sys.exit(f"Chưa có rule syncstream-{env.stage}-test-ivs-events: deploy Pipeline với "
                 "SYNCSTREAM_E1_TEST_EVENTS=1 (dev) hoặc dùng stage test")


def fire(env: Env, args, run: str):
    _check_rule(env)
    st = _state(run)
    events = env.client("events")
    n = len(st["sessions"])
    gap = args.window_s / max(1, n - 1) if n > 1 else 0
    log(f"Gửi {n} sự kiện Recording End trong {args.window_s} giây (cách nhau {gap:.1f} giây)")
    for i, s in enumerate(st["sessions"]):
        now = datetime.now(UTC)
        detail = {"channel_name": f"ss-e1-{run}", "stream_id": f"st-e1{i:02d}",
                  "recording_status": "Recording End", "recording_status_reason": "",
                  "recording_s3_bucket_name": env.bucket, "recording_s3_key_prefix": s["prefix"].rstrip("/"),
                  "recording_duration_ms": 600000, "recording_session_id": f"e1{run}{i:02d}"}
        res = events.put_events(Entries=[{"Source": SOURCE, "DetailType": DETAIL_TYPE, "Resources": [s["arn"]],
                                          "Detail": json.dumps(detail), "Time": now}])
        if res["FailedEntryCount"]:
            log(f"  PutEvents lỗi buổi {i + 1}: {res['Entries']}")
        s["fired_at"] = now.isoformat()
        log(f"  {i + 1}/{n} {s['id']}")
        if i < n - 1:
            time.sleep(gap)
    save(f"e1-{run}.json", st)


# ---------------------------------------------------------------- watch / report
TERMINAL = {"SUCCEEDED", "FAILED", "TIMED_OUT", "ABORTED"}


def _describe(sfn, arn):
    try:
        return sfn.describe_execution(executionArn=arn)
    except sfn.exceptions.ExecutionDoesNotExist:
        return None


def watch(env: Env, args, run: str):
    st = _state(run)
    sfn = env.client("stepfunctions")
    deadline = time.time() + args.timeout_min * 60
    while True:
        counts = {}
        for s in st["sessions"]:
            d = _describe(sfn, env.execution_arn(s["id"]))
            key = d["status"] if d else "CHƯA_CÓ"
            counts[key] = counts.get(key, 0) + 1
        ecs_running = len(env.client("ecs").list_tasks(cluster=env.cluster, desiredStatus="RUNNING",
                                                       family=f"syncstream-{env.stage}-ffmpeg")["taskArns"])
        log(f"execution: {counts} | task ffmpeg đang chạy: {ecs_running}")
        if sum(v for k, v in counts.items() if k in TERMINAL) == len(st["sessions"]):
            return
        if time.time() > deadline:
            log("Hết thời gian chờ; chạy report để xem phần đã xong")
            return
        time.sleep(30)


def _history(sfn, arn):
    events, token = [], None
    while True:
        kw = {"executionArn": arn, "maxResults": 1000}
        if token:
            kw["nextToken"] = token
        res = sfn.get_execution_history(**kw)
        events += res["events"]
        token = res.get("nextToken")
        if not token:
            return events


def _steps(history):
    entered, exited, retries, throttles = {}, {}, 0, 0
    current = None
    for e in history:
        t = e["type"]
        if t.endswith("StateEntered"):
            current = e["stateEnteredEventDetails"]["name"]
            entered.setdefault(current, e["timestamp"])
        elif t.endswith("StateExited"):
            exited[e["stateExitedEventDetails"]["name"]] = e["timestamp"]
        elif t == "TaskFailed":
            retries += 1
            text = json.dumps(e.get("taskFailedEventDetails", {}))
            if re.search(r"Throttl|TooManyRequests|Rate exceeded|LimitExceeded", text):
                throttles += 1

    def span(a, b):
        return (b - a).total_seconds() if a and b else None

    steps = {
        "EXTRACT_AUDIO": span(entered.get("EXTRACT_AUDIO"), exited.get("EXTRACT_AUDIO")),
        "TRANSCRIBE": span(entered.get("TRANSCRIBE"), entered.get("SUMMARIZE") or exited.get("TRANSCRIBE")),
        "SUMMARIZE": span(entered.get("SUMMARIZE"), exited.get("SUMMARIZE")),
        "PUBLISH": span(entered.get("PUBLISH"), exited.get("PUBLISH")),
    }
    # Retry bên trong Task được ghi trong history dưới dạng TaskFailed rồi TaskScheduled lại
    return steps, retries, throttles, len(history)


def _ffmpeg_tasks(env: Env, start: datetime, end: datetime):
    """Đọc sự kiện ECS Task State Change (rule đã ghi vào CloudWatch Logs) của task ffmpeg."""
    logs = env.client("logs")
    tasks, kw = {}, {"logGroupName": f"/syncstream/{env.stage}/ecs-tasks",
                     "startTime": int(start.timestamp() * 1000), "endTime": int(end.timestamp() * 1000)}
    while True:
        res = logs.filter_log_events(**kw)
        for e in res["events"]:
            detail = json.loads(e["message"]).get("detail", {})
            if "ffmpeg" not in detail.get("taskDefinitionArn", ""):
                continue
            t = tasks.setdefault(detail["taskArn"], {})
            for k in ("createdAt", "startedAt", "stoppedAt", "stopCode", "lastStatus"):
                if detail.get(k):
                    t[k] = detail[k]
            for c in detail.get("containers", []):
                if c.get("exitCode") is not None:
                    t["exitCode"] = c["exitCode"]
        if not res.get("nextToken"):
            break
        kw["nextToken"] = res["nextToken"]
    return tasks


def _ts(v):
    return datetime.fromisoformat(v.replace("Z", "+00:00")) if isinstance(v, str) else v


def report(env: Env, args, run: str):
    st = _state(run)
    sfn = env.client("stepfunctions")
    rows = []
    for s in st["sessions"]:
        d = _describe(sfn, env.execution_arn(s["id"]))
        row = {"session_id": s["id"], "prefix": s["prefix"], "fired_at": s.get("fired_at"),
               "status": d["status"] if d else "NO_EXECUTION"}
        if d:
            steps, retries, throttles, n_events = _steps(_history(sfn, d["executionArn"]))
            stop = d.get("stopDate")
            row.update({
                "started_at": d["startDate"].isoformat(), "stopped_at": stop.isoformat() if stop else None,
                "event_to_start_s": (d["startDate"] - _ts(s["fired_at"])).total_seconds() if s.get("fired_at") else None,
                "execution_s": (stop - d["startDate"]).total_seconds() if stop else None,
                "total_s": (stop - _ts(s["fired_at"])).total_seconds() if stop and s.get("fired_at") else None,
                "steps_s": steps, "retries": retries, "throttles": throttles, "history_events": n_events,
            })
        rows.append(row)

    fired = [_ts(s["fired_at"]) for s in st["sessions"] if s.get("fired_at")]
    stops = [_ts(r["stopped_at"]) for r in rows if r.get("stopped_at")]
    tasks = {}
    if fired:
        end = max(stops) if stops else datetime.now(UTC)
        tasks = _ffmpeg_tasks(env, min(fired), end)
    # Số task đồng thời theo thời gian (quét các mốc bắt đầu/kết thúc)
    marks = []
    for t in tasks.values():
        if t.get("startedAt"):
            marks.append((_ts(t["startedAt"]), 1))
            marks.append((_ts(t.get("stoppedAt") or datetime.now(UTC).isoformat()), -1))
    timeline, cur, peak = [], 0, 0
    for when, delta in sorted(marks):
        cur += delta
        peak = max(peak, cur)
        timeline.append({"t": when.isoformat(), "running": cur})
    waits = [(_ts(t["startedAt"]) - _ts(t["createdAt"])).total_seconds()
             for t in tasks.values() if t.get("startedAt") and t.get("createdAt")]
    ffmpeg_s = [(_ts(t["stoppedAt"]) - _ts(t["startedAt"])).total_seconds()
                for t in tasks.values() if t.get("startedAt") and t.get("stoppedAt")]

    totals = [r["total_s"] for r in rows if r.get("total_s") is not None and r["status"] == "SUCCEEDED"]
    audio_s = 0.0
    s3 = env.client("s3")
    for s in st["sessions"]:
        try:
            meta = json.loads(s3.get_object(Bucket=env.bucket, Key=s["prefix"] + "events/recording-ended.json")
                              ["Body"].read())
            audio_s += meta["media"]["hls"]["duration_ms"] / 1000
        except Exception:  # noqa: BLE001 - thiếu metadata thì bỏ qua phần ước tính này
            pass
    cost = {
        "transcribe_usd": round(audio_s * PRICE_TRANSCRIBE_S, 4),
        "fargate_ffmpeg_usd": round(sum(ffmpeg_s) / 3600 * (FFMPEG_VCPU * PRICE_FARGATE_ARM_VCPU_H
                                                             + FFMPEG_GB * PRICE_FARGATE_ARM_GB_H), 4),
        "step_functions_usd": round(sum(r.get("history_events", 0) for r in rows) / 2 * PRICE_SFN_TRANSITION, 4),
        "note": "Chưa gồm Bedrock (tính theo token, xem Cost Explorer) và Lambda (rất nhỏ)",
    }

    def stat(key):
        vals = [r["steps_s"][key] for r in rows if r.get("steps_s") and r["steps_s"].get(key) is not None]
        return {"p50": percentile(vals, 50), "p95": percentile(vals, 95), "max": max(vals) if vals else None}

    summary = {
        "run": run, "stage": env.stage, "sessions": len(rows),
        "status_counts": {k: sum(1 for r in rows if r["status"] == k) for k in {r["status"] for r in rows}},
        "total_s": {"p50": percentile(totals, 50), "p95": percentile(totals, 95), "max": max(totals) if totals else None},
        "nfr04_target_p95_s": 1800,
        "steps_s": {k: stat(k) for k in ("EXTRACT_AUDIO", "TRANSCRIBE", "SUMMARIZE", "PUBLISH")},
        "retries_total": sum(r.get("retries", 0) for r in rows),
        "throttles_total": sum(r.get("throttles", 0) for r in rows),
        "ffmpeg_tasks": len(tasks), "ffmpeg_peak_concurrent": peak,
        "ffmpeg_start_wait_s": {"p50": percentile(waits, 50), "p95": percentile(waits, 95),
                                "max": max(waits) if waits else None, "nfr06_target_s": 120},
        "ffmpeg_running_at_end": cur, "audio_minutes": round(audio_s / 60, 1), "cost_estimate": cost,
    }
    save(f"e1-{run}-report.json", {"summary": summary, "sessions": rows, "ffmpeg_timeline": timeline,
                                    "ffmpeg_tasks": tasks})
    md = [f"# E1 lượt {run} (stage {env.stage})", "",
          f"- Buổi: {len(rows)}; trạng thái: {summary['status_counts']}",
          f"- Tổng thời gian (sự kiện tới READY): p50 {summary['total_s']['p50']} s, p95 {summary['total_s']['p95']} s"
          f" (mục tiêu NFR-04 p95 ≤ 1800 s)",
          f"- Retry: {summary['retries_total']}; trong đó throttle: {summary['throttles_total']}",
          f"- Task ffmpeg: {len(tasks)}, đồng thời tối đa {peak}, còn chạy lúc kết thúc {cur};"
          f" chờ khởi động p95 {summary['ffmpeg_start_wait_s']['p95']} s (mục tiêu NFR-06 ≤ 120 s)",
          f"- Âm thanh: {summary['audio_minutes']} phút; chi phí ước tính: {cost}", "",
          "| Bước | p50 (s) | p95 (s) | max (s) |", "|---|---|---|---|"]
    md += [f"| {k} | {v['p50']} | {v['p95']} | {v['max']} |" for k, v in summary["steps_s"].items()]
    md += ["", "| Buổi | Trạng thái | Tổng (s) | Tách âm | Transcribe | Tóm tắt | Publish | Retry |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        sp = r.get("steps_s") or {}
        md.append(f"| {r['session_id'][:8]} | {r['status']} | {r.get('total_s')} | {sp.get('EXTRACT_AUDIO')} | "
                  f"{sp.get('TRANSCRIBE')} | {sp.get('SUMMARIZE')} | {sp.get('PUBLISH')} | {r.get('retries', '')} |")
    from exp_common import OUT
    (OUT / f"e1-{run}-report.md").write_text("\n".join(md) + "\n")
    print("\n".join(md[:8]))
    log(f"Báo cáo: scripts/out/e1-{run}-report.md và .json")


# ---------------------------------------------------------------- cleanup
def cleanup(env: Env, args, run: str):
    st = _state(run)
    ids = [s["id"] for s in st["sessions"]]
    log(f"Xóa {len(ids)} buổi và lớp E1 {run} trong RDS...")
    env.run_sql([
        ("DELETE FROM sessions WHERE id = ANY(CAST(:ids AS uuid[]))", {"ids": "{" + ",".join(ids) + "}"}),
        ("DELETE FROM classes WHERE id = :cid", {"cid": st["class_id"]}),
    ])
    s3 = env.client("s3")
    keys = []
    for sid in ids:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=env.bucket, Prefix=f"derived/{sid}/"):
            keys += [{"Key": o["Key"]} for o in page.get("Contents", [])]
    if args.recordings:
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=env.bucket, Prefix=TEST_ROOT + "/"):
            keys += [{"Key": o["Key"]} for o in page.get("Contents", [])]
    for i in range(0, len(keys), 1000):
        s3.delete_objects(Bucket=env.bucket, Delete={"Objects": keys[i:i + 1000], "Quiet": True})
    tr = env.client("transcribe")
    gone = 0
    for sid in ids:
        try:
            tr.delete_transcription_job(TranscriptionJobName=f"ss-{sid}")
            gone += 1
        except tr.exceptions.BadRequestException:
            pass
    log(f"Đã xóa {len(keys)} object S3, {gone} job Transcribe còn sót. Lịch sử execution giữ lại làm bằng chứng.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["prepare", "seed", "fire", "watch", "report", "cleanup", "run"])
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--clip-s", type=int, default=600)
    ap.add_argument("--window-s", type=int, default=300)
    ap.add_argument("--timeout-min", type=int, default=60)
    ap.add_argument("--run", help="mã lượt (mặc định: lượt mới nhất; seed thì tạo mới)")
    ap.add_argument("--source-prefix", help="thư mục bản ghi nguồn ivs/v1/.../ (mặc định: bản dài nhất)")
    ap.add_argument("--source-bucket", help="bucket nguồn (mặc định bucket ghi hình của stage)")
    ap.add_argument("--recordings", action="store_true", help="cleanup xóa cả test-recordings/e1/")
    args = ap.parse_args()
    env = Env()
    log(f"Tài khoản {env.account}, stage {env.stage}, bucket {env.bucket}")
    if args.step == "prepare":
        return prepare(env, args)
    if args.step == "seed":
        return seed(env, args)
    if args.step == "run":
        run = seed(env, args)
        fire(env, args, run)
        watch(env, args, run)
        return report(env, args, run)
    run = args.run or _latest_run()
    if not run:
        sys.exit("Chưa có lượt nào: chạy seed trước")
    {"fire": fire, "watch": watch, "report": report, "cleanup": cleanup}[args.step](env, args, run)


if __name__ == "__main__":
    main()
