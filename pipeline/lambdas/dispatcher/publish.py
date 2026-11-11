"""PUBLISH: Lambda `publish` trong VPC (S2.04; Kiến trúc mục 3; SRS 6.1, 6.5). Entry point: publish.handler.

Đọc `transcript.json` và `summary.json`, rồi trong MỘT transaction: xóa và chèn lại toàn bộ đoạn bản
ghi lời và chương của buổi, lưu tóm tắt, đặt `processing_status = READY`. Chạy lại (retry, Redrive,
execution `-r{n}`) cho cùng kết quả, không tạo dòng trùng.

Chương lưu `start_s` lấy từ đoạn `start_chunk` (SRS 6.5: LLM không tự tạo mốc thời gian).
Lỗi kết nối RDS báo `DatabaseUnavailable` để Step Functions retry 3 lần.

Biến môi trường: RECORDINGS_BUCKET, cùng biến kết nối DB với dispatcher (handler.py).
"""

import json
import logging
import os
from functools import cache

import boto3
import psycopg

import handler as base


class DatabaseUnavailable(Exception):
    """Không kết nối hoặc mất kết nối RDS; Step Functions retry."""


@cache
def _s3():
    return boto3.client("s3")


def _read_json(bucket, key):
    return json.loads(_s3().get_object(Bucket=bucket, Key=key)["Body"].read())


def publish(connection, session_id, transcript, summary):
    chunks = transcript["chunks"]
    starts = {c["no"]: float(c["start_s"]) for c in chunks}
    chapters = []
    for ord_, chapter in enumerate(summary["chapters"]):
        if chapter["start_chunk"] not in starts:
            raise ValueError(f"start_chunk {chapter['start_chunk']} không có trong transcript.json")
        chapters.append((session_id, ord_, chapter["title"], starts[chapter["start_chunk"]]))

    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT processing_status FROM sessions WHERE id = %s FOR UPDATE", (session_id,))
        row = cursor.fetchone()
        if row is None:
            raise ValueError(f"không có buổi {session_id}")
        cursor.execute("DELETE FROM transcript_chunks WHERE session_id = %s", (session_id,))
        cursor.execute("DELETE FROM chapters WHERE session_id = %s", (session_id,))
        cursor.executemany(
            "INSERT INTO transcript_chunks (session_id, no, start_s, end_s, text) VALUES (%s, %s, %s, %s, %s)",
            [(session_id, c["no"], c["start_s"], c["end_s"], c["text"]) for c in chunks])
        cursor.executemany("INSERT INTO chapters (session_id, ord, title, start_s) VALUES (%s, %s, %s, %s)",
                           chapters)
        cursor.execute(
            """UPDATE sessions SET summary = %s, duration_s = %s, updated_at = now() WHERE id = %s""",
            (summary["summary"], transcript.get("duration_s"), session_id))
        # Chỉ tiến tới READY; buổi đã READY (chạy lại -r{n}) chỉ được làm mới nội dung.
        cursor.execute(
            """UPDATE sessions SET processing_status = 'READY', ready_at = now(),
                   failed_step = NULL, failure_reason = NULL, updated_at = now()
               WHERE id = %s AND processing_status <> 'READY' RETURNING id""", (session_id,))
        became_ready = cursor.fetchone() is not None
    return {"chunks": len(chunks), "chapters": len(chapters), "became_ready": became_ready}


def handler(event, context):
    session_id = str(event["session_id"])
    bucket = os.environ["RECORDINGS_BUCKET"]
    prefix = f"derived/{session_id}/"
    transcript = _read_json(bucket, prefix + "transcript.json")
    summary = _read_json(bucket, prefix + "summary.json")
    try:
        result = publish(base._get_connection(), session_id, transcript, summary)
    except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
        base._discard_connection()
        base._log({"session_id": session_id, "message": "publish_db_unavailable", "error": str(exc)[:300]},
                  logging.ERROR)
        raise DatabaseUnavailable(str(exc)[:300]) from exc
    base._log({"session_id": session_id, "message": "published", **result})
    return {"chunks": result["chunks"], "chapters": result["chapters"]}
