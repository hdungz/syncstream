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


def _transition(cursor, session_id, action, occurred_at, prefix):
    """The caller holds the session row lock until every change commits."""
    changed = []
    if action == "Stream Start":
        cursor.execute(
            """UPDATE sessions SET session_status = 'LIVE', live_at = %s, updated_at = now()
               WHERE id = %s AND session_status IN ('SCHEDULED') RETURNING id""",
            (occurred_at, session_id),
        )
        if cursor.fetchone():
            changed.extend(["session_status", "live_at"])
    elif action == "Recording Start":
        cursor.execute(
            """UPDATE sessions SET recording_status = 'RECORDING',
                   recording_started_at = %s, updated_at = now()
               WHERE id = %s AND recording_status IN ('NONE') RETURNING id""",
            (occurred_at, session_id),
        )
        if cursor.fetchone():
            changed.extend(["recording_status", "recording_started_at"])
    elif action in {"Recording Start Failure", "Recording End Failure"}:
        cursor.execute(
            """UPDATE sessions SET recording_status = 'RECORDING_FAILED', updated_at = now()
               WHERE id = %s AND recording_status IN ('NONE', 'RECORDING') RETURNING id""",
            (session_id,),
        )
        if cursor.fetchone():
            changed.append("recording_status")
    elif action == "Recording End":
        cursor.execute(
            """UPDATE sessions SET recording_status = 'RECORDED', recording_prefix = %s,
                   recorded_at = %s, updated_at = now()
               WHERE id = %s AND recording_status IN ('NONE', 'RECORDING') RETURNING id""",
            (prefix, occurred_at, session_id),
        )
        if cursor.fetchone():
            changed.extend(["recording_status", "recording_prefix", "recorded_at"])
        else:
            # The supplied schema retains only the canonical prefix. This counts
            # different-prefix deliveries; deduplicating those deliveries across
            # cold starts would require a durable set of extra recording prefixes.
            cursor.execute(
                """UPDATE sessions SET extra_recording_count = extra_recording_count + 1,
                       updated_at = now()
                   WHERE id = %s AND recording_status IN ('RECORDED')
                       AND recording_prefix IS DISTINCT FROM %s RETURNING id""",
                (session_id, prefix),
            )
            if cursor.fetchone():
                changed.append("extra_recording_count")
            # A terminal recording is immutable. An extra recording only changes
            # the counter; it must not touch any session status or timestamps.
            return changed

    if action in {"Stream End", "Recording End"}:
        cursor.execute(
            """UPDATE sessions SET session_status = 'ENDED', ended_at = %s, updated_at = now()
               WHERE id = %s AND session_status IN ('SCHEDULED', 'LIVE') RETURNING id""",
            (occurred_at, session_id),
        )
        if cursor.fetchone():
            changed.extend(["session_status", "ended_at"])
    return changed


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
                if action == "Recording End":
                    raw_prefix = detail.get("recording_s3_key_prefix")
                    if not isinstance(raw_prefix, str) or not raw_prefix.rstrip("/"):
                        raise ValueError("Recording End requires recording_s3_key_prefix")
                    prefix = raw_prefix.rstrip("/") + "/"
                changed = _transition(cursor, session_id, action, occurred_at, prefix)
                fields["changed"] = changed + (["updated_at"] if changed else [])
                if "extra_recording_count" in changed:
                    level = logging.WARNING
                    fields.update(message="extra_recording", recording_prefix=prefix)
    except Exception as exc:
        # Do not retry an ambiguous COMMIT in-process. EventBridge can redeliver;
        # the next invocation reconnects. State transitions are replay-safe;
        # extra-prefix counting has the schema limitation documented above.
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
