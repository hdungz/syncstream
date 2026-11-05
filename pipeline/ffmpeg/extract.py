"""EXTRACT_AUDIO: tách âm thanh từ bản ghi HLS của IVS ra derived/{session_id}/audio.m4a (SRS 6.4).

Chạy trong Fargate task, Step Functions gọi bằng ecs:runTask.sync. Lỗi thì thoát mã khác 0 để
runTask.sync báo TaskFailed (spike S0.08). Chạy lại cho cùng kết quả: chỉ ghi đè audio.m4a.

Biến môi trường:
  RECORDINGS_BUCKET  bucket ghi hình
  RECORDING_PREFIX   ivs/v1/{account}/{channel}/{yyyy}/{m}/{d}/{h}/{mm}/{recording_id}/
  SESSION_ID         id buổi học
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile

import boto3

s3 = boto3.client("s3")


def log(msg: str, **kw) -> None:
    print(json.dumps({"msg": msg, "session_id": os.environ.get("SESSION_ID"), **kw}, ensure_ascii=False), flush=True)


def download_hls(bucket: str, prefix: str, dest: pathlib.Path) -> pathlib.Path:
    hls_prefix = prefix.rstrip("/") + "/media/hls/"
    n = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=hls_prefix):
        for obj in page.get("Contents", []):
            target = dest / obj["Key"][len(hls_prefix):]
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, obj["Key"], str(target))
            n += 1
    if n == 0:
        raise RuntimeError(f"không có file HLS dưới s3://{bucket}/{hls_prefix}")
    master = dest / "master.m3u8"
    if not master.exists():
        raise RuntimeError("không có master.m3u8")
    log("downloaded", files=n)
    return master


def probe_duration(path: pathlib.Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def main() -> int:
    bucket, prefix, session_id = (os.environ[k] for k in ("RECORDINGS_BUCKET", "RECORDING_PREFIX", "SESSION_ID"))
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR", "/tmp")) as tmp:
        work = pathlib.Path(tmp)
        master = download_hls(bucket, prefix, work / "hls")
        audio = work / "audio.m4a"
        # Mono 16 kHz đủ cho nhận dạng giọng nói, file nhỏ hơn nhiều so với giữ nguyên stereo 48 kHz.
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-allowed_extensions", "ALL",
                        "-i", str(master), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                        "-c:a", "aac", "-b:a", "64k", str(audio)], check=True)
        duration = probe_duration(audio)
        if duration < 1:
            raise RuntimeError(f"audio quá ngắn: {duration}s")
        key = f"derived/{session_id}/audio.m4a"
        s3.upload_file(str(audio), bucket, key, ExtraArgs={"ContentType": "audio/mp4"})
        log("uploaded", key=key, duration_s=round(duration, 1), bytes=audio.stat().st_size)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 - mọi lỗi đều phải thành exit code khác 0
        log("failed", error=str(e))
        sys.exit(1)
