"""EXTRACT_AUDIO: tách âm thanh từ bản ghi HLS của IVS ra derived/{session_id}/audio.m4a (SRS 6.4).

Chạy trong Fargate task, Step Functions gọi bằng ecs:runTask.sync. Lỗi thì thoát mã khác 0 để
runTask.sync báo TaskFailed (spike S0.08). Chạy lại cho cùng kết quả: chỉ ghi đè audio.m4a.

Một buổi có thể có nhiều mảnh ghi hình (OBS rớt lâu hơn cửa sổ nối 60 giây, SRS 5.5): mỗi mảnh
tách âm thanh riêng rồi nối theo thứ tự thành một file, khớp với playlist xem lại nối các mảnh.

Biến môi trường:
  RECORDINGS_BUCKET   bucket ghi hình
  RECORDING_PREFIXES  mảng JSON các thư mục mảnh theo thứ tự ghi (state machine truyền vào)
  RECORDING_PREFIX    một thư mục mảnh; dùng khi không có RECORDING_PREFIXES (chạy tay S1.12)
  SESSION_ID          id buổi học
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import boto3

s3 = boto3.client("s3")


def log(msg: str, **kw) -> None:
    print(json.dumps({"msg": msg, "session_id": os.environ.get("SESSION_ID"), **kw}, ensure_ascii=False), flush=True)


def pick_audio_variant(master: str) -> str | None:
    """Playlist con nhẹ nhất có âm thanh trong master; None nếu master không có biến thể.

    Kênh chuyển mã (ADVANCED_HD) ghi nhiều mức (720p, 480p, 360p, 160p) và mọi mức có cùng âm thanh đã chuyển mã,
    nên tách âm thanh chỉ cần tải mức nhỏ nhất, không tải cả video 720p (NFR-23: thời gian xử lý không tăng).
    """
    rows = [line.strip() for line in master.splitlines() if line.strip()]
    best: tuple[int, str] | None = None
    for i, row in enumerate(rows):
        if not row.startswith("#EXT-X-STREAM-INF:"):
            continue
        uri = next((r for r in rows[i + 1:] if not r.startswith("#")), None)
        codecs = re.search(r'CODECS="([^"]*)"', row)
        if uri is None or (codecs and "mp4a" not in codecs.group(1)):
            continue
        bandwidth = int(m.group(1)) if (m := re.search(r"BANDWIDTH=(\d+)", row)) else 0
        if best is None or bandwidth < best[0]:
            best = (bandwidth, uri)
    return best[1] if best else None


def download_hls(bucket: str, prefix: str, dest: pathlib.Path) -> pathlib.Path:
    """Tải bản ghi HLS của một mảnh, trả playlist đưa cho ffmpeg: playlist con có âm thanh nhẹ nhất nếu master có
    nhiều mức, ngược lại chính master (kênh BASIC một mức, chạy như trước)."""
    hls_prefix = prefix.rstrip("/") + "/media/hls/"
    dest.mkdir(parents=True, exist_ok=True)
    master = dest / "master.m3u8"
    try:
        s3.download_file(bucket, hls_prefix + "master.m3u8", str(master))
    except Exception as e:  # không có master thì báo lỗi rõ ràng như trước
        raise RuntimeError(f"không có master.m3u8 dưới s3://{bucket}/{hls_prefix}") from e
    variant = pick_audio_variant(master.read_text())
    sub = ""
    if variant and "/" in variant and ".." not in variant.split("/") and not variant.startswith(("/", "http")):
        sub = variant.rsplit("/", 1)[0] + "/"
    n = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=hls_prefix + sub):
        for obj in page.get("Contents", []):
            rel = obj["Key"][len(hls_prefix):]
            if rel == "master.m3u8":
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, obj["Key"], str(target))
            n += 1
    if n == 0:
        raise RuntimeError(f"không có file HLS dưới s3://{bucket}/{hls_prefix}{sub}")
    playlist = dest / variant if sub else master
    if not playlist.exists():
        raise RuntimeError(f"không có {playlist.name}")
    log("downloaded", files=n, variant=variant if sub else "master")
    return playlist


def probe_duration(path: pathlib.Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def recording_prefixes() -> list[str]:
    raw = os.environ.get("RECORDING_PREFIXES")
    prefixes = json.loads(raw) if raw else [os.environ["RECORDING_PREFIX"]]
    if not isinstance(prefixes, list) or not prefixes or not all(isinstance(p, str) and p for p in prefixes):
        raise RuntimeError(f"RECORDING_PREFIXES không hợp lệ: {raw!r}")
    return prefixes


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def main() -> int:
    bucket, session_id = os.environ["RECORDINGS_BUCKET"], os.environ["SESSION_ID"]
    prefixes = recording_prefixes()
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR", "/tmp")) as tmp:
        work = pathlib.Path(tmp)
        parts = []
        for i, prefix in enumerate(prefixes):
            playlist = download_hls(bucket, prefix, work / f"hls{i}")
            part = work / f"part{i}.m4a"
            # Mono 16 kHz đủ cho nhận dạng giọng nói, file nhỏ hơn nhiều so với giữ nguyên stereo 48 kHz.
            ffmpeg("-allowed_extensions", "ALL", "-i", str(playlist), "-map", "0:a:0", "-vn", "-ac", "1",
                   "-ar", "16000", "-c:a", "aac", "-b:a", "64k", str(part))
            log("fragment_extracted", index=i, prefix=prefix, duration_s=round(probe_duration(part), 1))
            parts.append(part)
        audio = work / "audio.m4a"
        if len(parts) == 1:
            parts[0].rename(audio)
        else:
            # Các mảnh cùng thông số mã hóa nên nối bằng concat demuxer, không mã hóa lại.
            listing = work / "parts.txt"
            listing.write_text("".join(f"file '{p}'\n" for p in parts))
            ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(audio))
        duration = probe_duration(audio)
        if duration < 1:
            raise RuntimeError(f"audio quá ngắn: {duration}s")
        key = f"derived/{session_id}/audio.m4a"
        s3.upload_file(str(audio), bucket, key, ExtraArgs={"ContentType": "audio/mp4"})
        log("uploaded", key=key, fragments=len(parts), duration_s=round(duration, 1), bytes=audio.stat().st_size)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 - mọi lỗi đều phải thành exit code khác 0
        log("failed", error=str(e))
        sys.exit(1)
