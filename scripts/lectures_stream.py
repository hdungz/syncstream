"""Phát nhiều file bài giảng cùng lúc vào các buổi học thật (NFR-05 và dữ liệu cho NFR-18).

  uv run --with "boto3[crt]" python scripts/lectures_stream.py <file1> <file2> <file3> [--title "..."]

Dùng giáo viên thử của scripts/e2e_dev.py: tạo một lớp "Bài giảng mẫu", mỗi file một buổi học (kênh IVS riêng),
phát cả các file cùng lúc bằng ffmpeg (-re, thời gian thực) thay OBS: 720p 30 fps, khoảng 1,5 Mbps, không vượt giới
hạn kênh BASIC. Phát xong, giáo viên kết thúc từng buổi; pipeline tự xử lý. Script chờ cả các buổi READY (hoặc FAILED)
rồi ghi thời gian vào scripts/out/lectures.json. In mã lớp để người chấm dùng tài khoản thật ghi danh trên web.

NFR-05: các buổi kết thúc trong vòng 2 phút, cả các buổi phải có bản xem lại và READY.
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
from exp_common import save  # noqa: E402


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def duration_of(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--no-same-length", dest="same_length", action="store_false",
                    help="không cắt các bài về cùng độ dài (mặc định cắt để kết thúc cùng lúc)")
    ap.add_argument("--title", default="Bài giảng mẫu (NFR-05, NFR-18)")
    args = ap.parse_args()
    files = [str(pathlib.Path(f).expanduser().resolve()) for f in args.files]
    durations = [duration_of(f) for f in files]
    for f, d in zip(files, durations):
        log(f"{pathlib.Path(f).name}: {d / 60:.1f} phút")
    # Cắt mọi bài về độ dài bài ngắn nhất để các buổi kết thúc cùng lúc (NFR-05: trong vòng 2 phút)
    cut_s = int(min(durations)) if args.same_length else None
    st = e2e.load()
    if not st.get("users"):
        sys.exit("Chưa có giáo viên thử: chạy scripts/e2e_dev.py setup trước")
    t = e2e.token_for(st, "teacher")
    code, cls = e2e.http("POST", "/api/classes", t, {"name": args.title})
    log(f"Lớp '{args.title}', mã lớp để ghi danh trên web: {cls['join_code']}")
    runs = []
    for i, f in enumerate(files, 1):
        code, ses = e2e.http("POST", f"/api/classes/{cls['id']}/sessions", t,
                             {"title": f"Bài {i}: {pathlib.Path(f).stem}", "scheduled_at": datetime.now(UTC).isoformat()})
        b = e2e.http("GET", f"/api/sessions/{ses['id']}/broadcast", t)[1]
        runs.append({"file": f, "session_id": ses["id"], "url": b["ingest_endpoint"] + b["stream_key"]})
    result = {"class_id": cls["id"], "join_code": cls["join_code"], "sessions": []}

    def stream(run):
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-i", run["file"], *(["-t", str(cut_s)] if cut_s else []),
               "-vf", "scale=-2:720,fps=30", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "1500k",
               "-maxrate", "1800k", "-bufsize", "3000k", "-g", "60", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-f", "flv", run["url"]]
        run["started_at"] = datetime.now(UTC).isoformat()
        run["ffmpeg_exit"] = subprocess.run(cmd).returncode
        run["stopped_at"] = datetime.now(UTC).isoformat()
        code, _ = e2e.http("POST", f"/api/sessions/{run['session_id']}/end", e2e.token_for(st, "teacher"))
        run["ended_at"] = datetime.now(UTC).isoformat()
        log(f"{pathlib.Path(run['file']).name}: ffmpeg thoát {run['ffmpeg_exit']}, kết thúc buổi {code}")

    threads = [threading.Thread(target=stream, args=(r,)) for r in runs]
    for th in threads:
        th.start()
    log(f"Đang phát {len(runs)} bài cùng lúc...")
    for th in threads:
        th.join()
    log("Đã phát xong, chờ xử lý tới READY")
    t0 = time.time()
    pending = {r["session_id"] for r in runs}
    while pending and time.time() - t0 < 3600:
        tok = e2e.token_for(st, "teacher")
        for r in runs:
            if r["session_id"] not in pending:
                continue
            cur = e2e.http("GET", f"/api/sessions/{r['session_id']}/status", tok)[1]
            if cur.get("processing_status") in ("READY", "FAILED"):
                r["final"] = cur
                r["final_at"] = datetime.now(UTC).isoformat()
                pending.discard(r["session_id"])
                log(f"{pathlib.Path(r['file']).name}: {cur['processing_status']}")
        time.sleep(20)
    ends = [datetime.fromisoformat(r["ended_at"]) for r in runs]
    result["sessions"] = runs
    result["end_spread_s"] = (max(ends) - min(ends)).total_seconds()
    save("lectures.json", result)
    log(f"Các buổi kết thúc cách nhau tối đa {result['end_spread_s']:.0f} s (NFR-05: trong 2 phút). "
        f"Kết quả: scripts/out/lectures.json; mã lớp {cls['join_code']}")


if __name__ == "__main__":
    main()
