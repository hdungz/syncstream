"""Forward-only IVS event handling; Lambda entry point: handler.handler."""

import json
import logging
import os
import sys
from datetime import datetime
from functools import cache

import boto3
import psycopg
from botocore.config import Config
from psycopg.rows import dict_row


LOGGER = logging.getLogger("syncstream.dispatcher")
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False
if not LOGGER.handlers:
    _stream = logging.StreamHandler(sys.stdout)
    _stream.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(_stream)

_connection = None

STREAM_TYPE = "IVS Stream State Change"
RECORDING_TYPE = "IVS Recording State Change"
EVENTS = {
    STREAM_TYPE: {"Stream Start", "Stream End"},
    RECORDING_TYPE: {
        "Recording Start", "Recording End",
        "Recording Start Failure", "Recording End Failure",
    },
}


@cache
def _connection_settings():
    """Fetch credentials once per execution environment, on first DB use."""
    if url := os.environ.get("DATABASE_URL"):
        # Accept the backend's SQLAlchemy URL as well as a libpq URL.
        return {"conninfo": url.replace("postgresql+psycopg://", "postgresql://", 1)}

    host = os.environ["DB_HOST"]
    dbname = os.environ["DB_NAME"]
    secret_arn = os.environ["DB_SECRET_ARN"]
    client = boto3.client(
        "secretsmanager",
        config=Config(
            connect_timeout=5, read_timeout=5,
            retries={"mode": "standard", "total_max_attempts": 3},
        ),
    )
    secret = json.loads(client.get_secret_value(SecretId=secret_arn)["SecretString"])
    return {
        "host": host,
        "port": int(os.environ.get("DB_PORT", "5432")),
        "dbname": dbname,
        "sslmode": os.environ.get("DB_SSLMODE", "require"),
        "user": secret["username"],
        "password": secret["password"],
    }


def _get_connection():
    global _connection
    if _connection is None or _connection.closed or _connection.broken:
        _connection = psycopg.connect(
            **_connection_settings(), autocommit=False,
            connect_timeout=5, row_factory=dict_row,
        )
    return _connection


def _discard_connection():
    global _connection
    if _connection is not None:
        _connection.close()
        _connection = None


def _log(fields, level=logging.INFO):
    LOGGER.log(level, json.dumps({"level": logging.getLevelName(level), **fields}, default=str))


def _would_start_execution(fields):
    """Phase 1 placeholder; share the event summary to emit one JSON line."""
    _log({**fields, "message": "would_start_execution",
          "execution_name": f"ss-{fields['session_id']}"})


# Chốt trạng thái ghi hình. Chỉ chạy khi buổi đã ENDED (giáo viên bấm kết thúc) và không còn mảnh
# nào đang ghi. Câu lệnh này có bản giống hệt trong backend/app/db/repo.py (FINALIZE_RECORDING_SQL);
# sửa một bên thì sửa cả bên kia.
FINALIZE_RECORDING_SQL = """
UPDATE sessions s SET
    recording_status = CASE WHEN r.ok > 0 THEN 'RECORDED' ELSE 'RECORDING_FAILED' END,
    recording_prefix = r.first_prefix,
    recorded_at = CASE WHEN r.ok > 0 THEN r.last_end END,
    updated_at = now()
FROM (
    SELECT count(*) FILTER (WHERE status = 'ENDED') AS ok,
           count(*) FILTER (WHERE status = 'RECORDING') AS open,
           count(*) AS total,
           (array_agg(prefix ORDER BY started_at NULLS LAST, ended_at, prefix)
                FILTER (WHERE status = 'ENDED'))[1] AS first_prefix,
           max(ended_at) AS last_end
    FROM session_recordings WHERE session_id = %(id)s
) r
WHERE s.id = %(id)s AND s.session_status = 'ENDED'
  AND s.recording_status IN ('NONE', 'RECORDING')
  AND r.total > 0 AND r.open = 0
RETURNING s.recording_status
"""


def _finalize_recording(cursor, session_id):
    cursor.execute(FINALIZE_RECORDING_SQL, {"id": session_id})
    row = cursor.fetchone()
    return row["recording_status"] if row else None


def _transition(cursor, session_id, action, occurred_at, prefix):
    """The caller holds the session row lock until every change commits.

    Buổi học chỉ chuyển ENDED khi giáo viên bấm kết thúc (API). Ở đây, Stream End chỉ đánh dấu
    mất tín hiệu; OBS rớt mạng rồi phát lại vẫn là cùng một buổi đang LIVE.
    """
    changed = []
    if action == "Stream Start":
        cursor.execute(
            """UPDATE sessions SET session_status = 'LIVE', live_at = %s, updated_at = now()
               WHERE id = %s AND session_status = 'SCHEDULED' RETURNING id""",
            (occurred_at, session_id),
        )
        if cursor.fetchone():
            changed.extend(["session_status", "live_at"])
    if action in {"Stream Start", "Stream End"}:
        # Sự kiện đến muộn (cũ hơn sự kiện đã ghi) không được ghi đè tín hiệu hiện tại.
        cursor.execute(
            """UPDATE sessions SET stream_online = %s, stream_state_at = %s, updated_at = now()
               WHERE id = %s AND session_status = 'LIVE'
                 AND (stream_state_at IS NULL OR stream_state_at <= %s)
                 AND (stream_online IS DISTINCT FROM %s OR stream_state_at IS DISTINCT FROM %s)
               RETURNING id""",
            (action == "Stream Start", occurred_at, session_id, occurred_at,
             action == "Stream Start", occurred_at),
        )
        if cursor.fetchone():
            changed.append("stream_online")
        return changed

    if action == "Recording Start":
        cursor.execute(
            """UPDATE sessions SET recording_status = 'RECORDING',
                   recording_started_at = %s, updated_at = now()
               WHERE id = %s AND recording_status = 'NONE' RETURNING id""",
            (occurred_at, session_id),
        )
        if cursor.fetchone():
            changed.extend(["recording_status", "recording_started_at"])
        if prefix:
            # Recording End có thể đến trước Recording Start; không kéo mảnh đã xong về RECORDING.
            cursor.execute(
                """INSERT INTO session_recordings (session_id, prefix, status, started_at)
                   VALUES (%s, %s, 'RECORDING', %s)
                   ON CONFLICT (session_id, prefix) DO UPDATE SET started_at = EXCLUDED.started_at
                   WHERE session_recordings.started_at IS NULL RETURNING prefix""",
                (session_id, prefix, occurred_at),
            )
            if cursor.fetchone():
                changed.append("recordings")
        return changed

    # Recording End hoặc lỗi ghi hình: chốt mảnh này rồi thử chốt cả buổi.
    if action == "Recording End":
        new_status = "ENDED"
    else:
        new_status = "FAILED"
    if not prefix:
        # Lỗi khởi động ghi hình có thể không kèm thư mục; vẫn lưu một dòng FAILED để khi chốt buổi
        # biết là đã có lần ghi hỏng (buổi không có mảnh ENDED nào sẽ thành RECORDING_FAILED).
        prefix = f"failure:{occurred_at.isoformat()}"
    if prefix:
        cursor.execute(
            """INSERT INTO session_recordings (session_id, prefix, status, ended_at)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (session_id, prefix) DO UPDATE
                   SET status = EXCLUDED.status, ended_at = EXCLUDED.ended_at
               WHERE session_recordings.status = 'RECORDING' RETURNING prefix""",
            (session_id, prefix, new_status, occurred_at),
        )
        if cursor.fetchone():
            changed.append("recordings")
    if "recordings" in changed:
        # Mảnh đầu tiên đã có: buổi chắc chắn đang ghi, kể cả khi Recording Start bị lỡ.
        cursor.execute(
            """UPDATE sessions SET recording_status = 'RECORDING', updated_at = now()
               WHERE id = %s AND recording_status = 'NONE' RETURNING id""",
            (session_id,),
        )
        if cursor.fetchone():
            changed.append("recording_status")
        final = _finalize_recording(cursor, session_id)
        if final:
            changed.extend(["recording_status", "recording_prefix", "recorded_at"]
                           if final == "RECORDED" else ["recording_status"])
    return list(dict.fromkeys(changed))


def handler(event, context):
    # AWS, "Using Amazon EventBridge with IVS", stream/recording examples:
    # https://docs.aws.amazon.com/ivs/latest/LowLatencyUserGuide/eventbridge.html
    # Streams use detail.event_name; recordings use detail.recording_status
    # (NOT event_name), recording_s3_key_prefix, recording_s3_bucket_name,
    # recording_status_reason, recording_duration_ms and recording_session_id.
    # The channel ARN is resources[0]; event time is the top-level time field.
    event_type = event.get("detail-type")
    detail = event.get("detail") or {}
    action = detail.get("recording_status" if event_type == RECORDING_TYPE else "event_name")
    resources = event.get("resources") or []
    channel_arn = resources[0] if resources else None
    fields = {
        "event_type": event_type, "event_name": action,
        "channel_arn": channel_arn, "session_id": None, "changed": [],
    }
    if event.get("source") != "aws.ivs" or action not in EVENTS.get(event_type, set()):
        fields["message"] = "unknown_event"
        _log(fields)
        return fields
    if not channel_arn:
        fields["message"] = "missing_channel_arn"
        _log(fields)
        return fields

    level = logging.ERROR if action.endswith("Failure") else logging.INFO
    if level == logging.ERROR:
        fields["recording_status_reason"] = detail.get("recording_status_reason")

    try:
        connection = _get_connection()
        with connection.transaction(), connection.cursor() as cursor:
            cursor.execute("SELECT id FROM sessions WHERE channel_arn = %s FOR UPDATE", (channel_arn,))
            row = cursor.fetchone()
            if row is None:
                fields["message"] = "unknown_channel"
            else:
                session_id = row["id"]
                fields["session_id"] = str(session_id)
                occurred_at = datetime.fromisoformat(event["time"].replace("Z", "+00:00"))
                if occurred_at.utcoffset() is None:
                    raise ValueError("EventBridge time must contain a timezone")
                prefix = None
                if event_type == RECORDING_TYPE:
                    raw_prefix = detail.get("recording_s3_key_prefix")
                    if isinstance(raw_prefix, str) and raw_prefix.rstrip("/"):
                        prefix = raw_prefix.rstrip("/") + "/"
                    elif action == "Recording End":
                        raise ValueError("Recording End requires recording_s3_key_prefix")
                changed = _transition(cursor, session_id, action, occurred_at, prefix)
                fields["changed"] = changed + (["updated_at"] if changed else [])
                if prefix:
                    fields["recording_prefix"] = prefix
    except Exception as exc:
        # Do not retry an ambiguous COMMIT in-process. EventBridge can redeliver;
        # the next invocation reconnects. Every transition is replay-safe.
        # transaction() rolls back SQL/validation errors; discard failed sockets.
        if isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError)):
            _discard_connection()
        _log({**fields, "changed": [], "message": "dispatch_failed",
              "error_type": type(exc).__name__}, logging.ERROR)
        raise

    if "recorded_at" in fields["changed"]:
        # TODO(S2.01): Start Step Functions here after the database commit.
        _would_start_execution(fields)
    else:
        _log(fields, level)
    return fields
