"""TRANSCRIBE: Lambda `transcribe-step` (S2.02; Kiến trúc mục 3; SRS 6.4, 6.5).

Mỗi lần gọi bảo đảm có job Transcribe tên cố định `ss-{session_id}` rồi báo trạng thái; state machine
chờ 30 giây giữa các lần hỏi. Job xong thì chia bản ghi lời thành đoạn khoảng 30 giây, ghi
`derived/{session_id}/transcript.json` và trả COMPLETED.

Chạy lại an toàn:
- Job đang chạy hoặc đã xong thì dùng lại, không tạo job trùng.
- Job FAILED thì xóa job rồi báo `TranscriptionJobFailed`; Step Functions retry (hoặc Redrive) gọi lại
  Lambda, Lambda không thấy job nên tạo job mới.
- `transcript.json` luôn ghi đè.

Biến môi trường: RECORDINGS_BUCKET. Entry point: handler.handler.
"""

import json
import logging
import os
import sys
from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

LOGGER = logging.getLogger("syncstream.transcribe_step")
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False
if not LOGGER.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(_h)

TARGET_CHUNK_S = 30.0   # SRS 6.5: mỗi đoạn khoảng 30 giây, cắt ở cuối câu
MIN_CHUNK_S = 20.0      # chưa đủ thì ghép thêm câu
MAX_CHUNK_S = 45.0      # câu quá dài (không có dấu câu) thì cắt giữa câu
SENTENCE_END = (".", "?", "!", "…")


class TranscriptionJobFailed(Exception):
    """Job Transcribe FAILED; job đã bị xóa để lần gọi sau tạo lại."""


class TranscribeThrottled(Exception):
    """Transcribe giới hạn tốc độ hoặc vượt quota job đồng thời; Step Functions retry có giãn cách."""


def _log(level=logging.INFO, **fields):
    LOGGER.log(level, json.dumps({"level": logging.getLevelName(level), **fields}, ensure_ascii=False, default=str))


_CONFIG = Config(connect_timeout=5, read_timeout=20, retries={"mode": "standard", "total_max_attempts": 3})


@cache
def _transcribe():
    return boto3.client("transcribe", config=_CONFIG)


@cache
def _s3():
    return boto3.client("s3", config=_CONFIG)


def _get_job(name):
    try:
        return _transcribe().get_transcription_job(TranscriptionJobName=name)["TranscriptionJob"]
    except ClientError as e:
        code, message = e.response["Error"]["Code"], e.response["Error"].get("Message", "")
        # Job không tồn tại: Transcribe trả BadRequestException "couldn't be found" (đã thử 11/11/2026).
        if code == "NotFoundException" or (code == "BadRequestException" and "couldn't be found" in message):
            return None
        if code in ("LimitExceededException", "ThrottlingException"):
            raise TranscribeThrottled(message) from e
        raise


def _start_job(name, bucket, session_id, language):
    try:
        _transcribe().start_transcription_job(
            TranscriptionJobName=name,
            LanguageCode=language,
            MediaFormat="m4a",
            Media={"MediaFileUri": f"s3://{bucket}/derived/{session_id}/audio.m4a"},
            OutputBucketName=bucket,
            OutputKey=f"derived/{session_id}/transcribe.json",
            Tags=[{"Key": "project", "Value": "syncstream"}, {"Key": "session_id", "Value": session_id}],
        )
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code == "ConflictException":
            return  # Lần gọi song song đã tạo job cùng tên; lần hỏi sau sẽ thấy job.
        if code in ("LimitExceededException", "ThrottlingException"):
            raise TranscribeThrottled(e.response["Error"].get("Message", "")) from e
        raise


def _words(transcribe_output):
    """Danh sách từ (start, end, text); dấu câu gắn vào từ đứng trước."""
    words = []
    for item in transcribe_output["results"]["items"]:
        text = item["alternatives"][0]["content"]
        if item["type"] == "punctuation":
            if words:
                start, end, prev = words[-1]
                words[-1] = (start, end, prev + text)
            continue
        words.append((float(item["start_time"]), float(item["end_time"]), text))
    return words


def chunk_transcript(session_id, transcribe_output):
    """Ghép từ thành đoạn khoảng 30 giây theo SRS 6.5, ưu tiên cắt ở cuối câu."""
    chunks, current = [], []

    def close():
        if current:
            chunks.append({"no": len(chunks), "start_s": round(current[0][0], 2),
                           "end_s": round(current[-1][1], 2), "text": " ".join(w[2] for w in current)})
            current.clear()

    for word in _words(transcribe_output):
        if current and word[1] - current[0][0] > MAX_CHUNK_S:
            close()  # Câu quá dài: cắt trước từ làm đoạn vượt trần.
        current.append(word)
        if word[1] - current[0][0] >= MIN_CHUNK_S and word[2].endswith(SENTENCE_END):
            close()
    # Phần dư quá ngắn (dưới 5 giây) ghép vào đoạn trước cho khỏi lẻ.
    if current and chunks and current[-1][1] - current[0][0] < 5:
        last = chunks[-1]
        last["end_s"] = round(current[-1][1], 2)
        last["text"] += " " + " ".join(w[2] for w in current)
        current.clear()
    close()
    duration = chunks[-1]["end_s"] if chunks else 0.0
    return {"session_id": session_id, "duration_s": duration, "chunks": chunks}


def _publish_transcript(bucket, session_id):
    key = f"derived/{session_id}/transcribe.json"
    raw = json.loads(_s3().get_object(Bucket=bucket, Key=key)["Body"].read())
    transcript = chunk_transcript(session_id, raw)
    if not transcript["chunks"]:
        # Âm thanh không có lời: không thể tóm tắt; để lỗi nổi lên cho người vận hành xem.
        raise ValueError("Transcribe không nhận ra lời nào")
    _s3().put_object(Bucket=bucket, Key=f"derived/{session_id}/transcript.json",
                     Body=json.dumps(transcript, ensure_ascii=False).encode(),
                     ContentType="application/json")
    return transcript


def handler(event, context):
    session_id = str(event["session_id"])
    language = event.get("language") or "vi-VN"
    bucket = os.environ["RECORDINGS_BUCKET"]
    name = f"ss-{session_id}"

    job = _get_job(name)
    if job is None:
        _start_job(name, bucket, session_id, language)
        _log(session_id=session_id, message="job_started", job=name)
        return {"status": "IN_PROGRESS"}

    status = job["TranscriptionJobStatus"]
    if status in ("QUEUED", "IN_PROGRESS"):
        return {"status": "IN_PROGRESS"}
    if status == "FAILED":
        reason = job.get("FailureReason", "")
        _transcribe().delete_transcription_job(TranscriptionJobName=name)
        _log(logging.ERROR, session_id=session_id, message="job_failed_deleted", job=name, reason=reason)
        raise TranscriptionJobFailed(reason or "Transcribe job FAILED")
    if status != "COMPLETED":
        raise RuntimeError(f"Trạng thái job lạ: {status}")

    transcript = _publish_transcript(bucket, session_id)
    _log(session_id=session_id, message="transcript_written", chunks=len(transcript["chunks"]),
         duration_s=transcript["duration_s"])
    return {"status": "COMPLETED", "chunks": len(transcript["chunks"]), "duration_s": transcript["duration_s"]}
