"""Giờ cao điểm thật, end-to-end: N lớp phát trực tiếp cùng lúc qua IVS, kết thúc gần nhau, học sinh vào xem
(SRS 8.1 NFR-05 mở rộng từ 3 lên 20 lớp; dữ liệu bài giảng cho NFR-18; bằng chứng lưu lượng cho báo cáo).

  uv run --with "boto3[crt]" python scripts/peak20.py --lecture <file> [--lecture <file> ...] \
      --filler <file> [--filler <file>] --classes 20 [--vus 300]

Khác E1 (sự kiện giả, bản ghi có sẵn): ở đây mọi thứ là thật. ffmpeg trên máy này đóng vai OBS của từng giáo viên,
đẩy RTMPS qua internet vào kênh IVS riêng của mỗi buổi; IVS ghi hình ra S3 và bắn sự kiện thật (aws.ivs) qua
EventBridge; giáo viên kết thúc buổi qua CloudFront -> API; pipeline tự chạy tới READY.

- File phải mã hóa sẵn (H.264 720p30, GOP 2 giây, khoảng 1,3 Mbps) để phát bằng -c copy, gần như không tốn CPU.
- Mỗi --lecture là một lớp phát trọn bài; các lớp còn lại (--classes trừ số bài giảng) phát lần lượt các --filler.
- Lớp dài bắt đầu trước, lớp ngắn bắt đầu sau, để mọi lớp KẾT THÚC CÙNG LÚC (như cùng giờ tan học).
- --vus > 0: 10 phút cuối chạy k6 (Docker), người dùng ảo chia đều vào các lớp đang phát.
Kết quả: scripts/out/peak20.json (mốc thời gian từng lớp, chênh lệch lúc kết thúc, thời gian tới READY) và
scripts/out/k6-peak20-*.json.
"""

import argparse
import json
import pathlib
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import e2e_dev as e2e  # noqa: E402
import k6_run  # noqa: E402
from exp_common import OUT, Env, percentile, save  # noqa: E402


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def duration_of(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 path], check=True, capture_output=True, text=True).stdout.strip())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lecture", action="append", default=[])
    ap.add_argument("--filler", action="append", default=[])
    ap.add_argument("--classes", type=int, default=20)
    ap.add_argument("--vus", type=int, default=300)
    ap.add_argument("--k6-users", type=int, default=10)
    ap.add_argument("--dry-run", action="store_true", help="chỉ in lịch phát, không tạo gì")
    args = ap.parse_args()
    plan = [{"file": f, "kind": "lecture"} for f in args.lecture]
    for i in range(args.classes - len(plan)):
        plan.append({"file": args.filler[i % len(args.filler)], "kind": "filler"})
    for p in plan:
        p["file"] = str(pathlib.Path(p["file"]).expanduser().resolve())
        p["duration_s"] = duration_of(p["file"])
    total = max(p["duration_s"] for p in plan)
    for p in plan:
        p["start_offset_s"] = round(total - p["duration_s"], 1)
    log(f"{len(plan)} lớp, tổng {total / 60:.1f} phút; lịch bắt đầu (phút): "
        + ", ".join(f"{pathlib.Path(p['file']).stem[:18]}@{p['start_offset_s'] / 60:.1f}" for p in plan))
    if args.dry_run:
        return

    env = Env()
    st = e2e.load()
    if not st.get("users"):
        sys.exit("Chưa có giáo viên thử: chạy scripts/e2e_dev.py setup trước")
    teacher = e2e.token_for(st, "teacher")
    code, cls = e2e.http("POST", "/api/classes", teacher, {"name": f"Giờ cao điểm {len(plan)} lớp"})
    log(f"Lớp tổng hợp, mã ghi danh trên web: {cls['join_code']}")
    for i, p in enumerate(plan, 1):
        title = f"Lớp {i:02d}: {pathlib.Path(p['file']).stem}"
        code, ses = e2e.http("POST", f"/api/classes/{cls['id']}/sessions", teacher,
                             {"title": title, "scheduled_at": datetime.now(UTC).isoformat()})
        if code != 201:
            sys.exit(f"Tạo buổi {i} lỗi {code}: {ses}")
        b = e2e.http("GET", f"/api/sessions/{ses['id']}/broadcast", teacher)[1]
        p.update(session_id=ses["id"], title=title, url=b["ingest_endpoint"] + b["stream_key"])
        time.sleep(0.3)  # CreateChannel giới hạn 5 lần/giây
    result = {"class_id": cls["id"], "join_code": cls["join_code"], "planned_total_s": total, "sessions": plan}

    def public(r):
        return {k: v for k, v in r.items() if k != "url"}  # không ghi stream key ra file

    def stream(p, t0):
        delay = t0 + p["start_offset_s"] - time.time()
        if delay > 0:
            time.sleep(delay)
        p["started_at"] = datetime.now(UTC).isoformat()
        log(f"Bắt đầu phát {p['title']}")
        proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-re", "-i", p["file"],
                                 "-c", "copy", "-f", "flv", p["url"]])
        # ffmpeg gửi đủ video đúng thời gian thực nhưng hay treo 1–15 phút lúc đóng kết nối RTMPS với IVS (đo 20/11:
        # "Resumed reading ... after a lag of 82s" ngay sau khung cuối). Hết thời lượng + 20 giây thì dừng như bấm
        # Stop Streaming trong OBS.
        try:
            p["ffmpeg_exit"] = proc.wait(timeout=p["duration_s"] + 20)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            p["ffmpeg_exit"] = "stopped_after_media_end"
        p["stopped_at"] = datetime.now(UTC).isoformat()
        # Lượt 20/11 01:16: API kẹt làm lệnh kết thúc quá thời gian chờ và luồng này chết, mất số đo. Thử lại như
        # giáo viên bấm lại nút, ghi số lần thử và thời gian tới khi thành công.
        p["end_attempts"], code = 0, None
        while p["end_attempts"] < 5 and code != 200:
            p["end_attempts"] += 1
            try:
                code, _ = e2e.http("POST", f"/api/sessions/{p['session_id']}/end", e2e.token_for(st, "teacher"))
            except Exception as exc:  # noqa: BLE001
                code = type(exc).__name__
                time.sleep(5)
        p["ended_at"] = datetime.now(UTC).isoformat()
        p["end_code"] = code
        p["end_latency_s"] = round((datetime.fromisoformat(p["ended_at"])
                                    - datetime.fromisoformat(p["stopped_at"])).total_seconds(), 1)
        log(f"{p['title']}: ffmpeg thoát {p['ffmpeg_exit']}, giáo viên kết thúc buổi {code}")

    t0 = time.time()
    result["t0"] = datetime.now(UTC).isoformat()
    threads = [threading.Thread(target=stream, args=(p, t0)) for p in plan]
    for th in threads:
        th.start()

    # k6 trong 10 phút cuối: người dùng ảo chia đều vào các lớp đang phát
    k6_thread = None
    if args.vus:
        def k6_job():
            wait = t0 + total - 11 * 60 - time.time()
            if wait > 0:
                time.sleep(wait)
            users = k6_run._users(args.k6_users)
            tokens = [k6_run._token(u) for u in users["users"]]
            for tok in tokens:
                e2e.http("POST", "/api/classes/join", tok, {"join_code": cls["join_code"]})
            ids = ",".join(p["session_id"] for p in plan)
            log(f"k6: {args.vus} người dùng ảo vào {len(plan)} lớp đang phát")
            k6_start = datetime.now(UTC)
            r = subprocess.run(
                ["docker", "run", "--rm", "-v", f"{pathlib.Path(__file__).parent / 'k6'}:/scripts:ro",
                 "-v", f"{OUT}:/out", "-e", f"BASE={e2e.BASE}", "-e", f"SESSION_IDS={ids}",
                 "-e", f"VUS={args.vus}", "-e", "HOLD=8m", "-e", f"TOKENS={json.dumps(tokens)}",
                 "grafana/k6:0.54.0", "run", "--quiet", "--summary-export=/out/k6-peak20-summary.json",
                 "/scripts/nfr07.js"], capture_output=True, text=True)
            result["k6"] = {"exit": r.returncode, "start": k6_start.isoformat(), "end": datetime.now(UTC).isoformat()}
            log(f"k6 xong (exit {r.returncode})")
        k6_thread = threading.Thread(target=k6_job)
        k6_thread.start()

    # Ghi số lớp đang LIVE và số task API mỗi phút
    ecs = env.client("ecs")
    timeline = []
    while any(th.is_alive() for th in threads):
        live = sum(1 for p in plan if p.get("started_at") and not p.get("stopped_at"))
        svc = ecs.describe_services(cluster=env.cluster, services=[env.api_service])["services"][0]
        timeline.append({"t": round(time.time() - t0), "streaming": live, "api_desired": svc["desiredCount"],
                         "api_running": svc["runningCount"]})
        save("peak20.json", {**result, "sessions": [public(p) for p in plan], "timeline": timeline})
        time.sleep(60)
    for th in threads:
        th.join()
    if k6_thread:
        k6_thread.join()
    ends = [datetime.fromisoformat(p["ended_at"]) for p in plan]
    result["end_spread_s"] = (max(ends) - min(ends)).total_seconds()
    log(f"Mọi lớp đã kết thúc; chênh lệch lúc kết thúc {result['end_spread_s']:.0f} s. Chờ xử lý tới READY...")

    pending = {p["session_id"] for p in plan}
    tw = time.time()
    while pending and time.time() - tw < 5400:
        tok = e2e.token_for(st, "teacher")
        for p in plan:
            if p["session_id"] not in pending:
                continue
            try:
                cur = e2e.http("GET", f"/api/sessions/{p['session_id']}/status", tok)[1]
            except Exception:  # noqa: BLE001
                continue
            if cur.get("recording_status") == "RECORDED" and "recorded_seen_at" not in p:
                p["recorded_seen_at"] = datetime.now(UTC).isoformat()
            if cur.get("processing_status") in ("READY", "FAILED"):
                p["final"] = cur["processing_status"]
                p["final_seen_at"] = datetime.now(UTC).isoformat()
                pending.discard(p["session_id"])
                log(f"{p['title']}: {p['final']}")
        timeline.append({"t": round(time.time() - t0), "pending": len(pending)})
        time.sleep(20)
    for p in plan:
        end = datetime.fromisoformat(p["ended_at"])
        for k in ("recorded_seen_at", "final_seen_at"):
            if p.get(k):
                p[k.replace("_seen_at", "_after_end_s")] = round((datetime.fromisoformat(p[k]) - end).total_seconds())
    finals = [p.get("final_after_end_s") for p in plan if p.get("final") == "READY"]
    result["summary"] = {
        "classes": len(plan), "ready": sum(p.get("final") == "READY" for p in plan),
        "failed": sum(p.get("final") == "FAILED" for p in plan), "pending": len(pending),
        "ffmpeg_errors": sum(p["ffmpeg_exit"] not in (0, "stopped_after_media_end") for p in plan), "end_spread_s": result["end_spread_s"],
        "end_ok": sum(p.get("end_code") == 200 for p in plan),
        "end_attempts_max": max(p.get("end_attempts", 0) for p in plan),
        "end_latency_s_max": max(p.get("end_latency_s", 0) for p in plan),
        "end_to_ready_s": {"p50": percentile(finals, 50), "p95": percentile(finals, 95),
                           "max": max(finals) if finals else None},
        "end_to_recorded_s_p95": percentile([p.get("recorded_after_end_s") for p in plan
                                             if p.get("recorded_after_end_s") is not None], 95),
    }
    save("peak20.json", {**result, "sessions": [public(p) for p in plan], "timeline": timeline})
    log(f"Kết quả: {json.dumps(result['summary'], ensure_ascii=False)}")
    log(f"Chi tiết: scripts/out/peak20.json; mã lớp {cls['join_code']}")


if __name__ == "__main__":
    main()
