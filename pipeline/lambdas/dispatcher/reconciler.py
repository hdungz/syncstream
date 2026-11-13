"""Lambda `reconciler` (S2.05; Kiến trúc 7.2; SRS 6.1). Entry point: reconciler.handler.

EventBridge Scheduler gọi mỗi 10 phút. Bắt các buổi mà sự kiện đến muộn, trùng, sai thứ tự hoặc không
đến; mọi cập nhật đều có điều kiện nên chạy chồng với dispatcher vẫn an toàn.

1. Buổi chưa có bản ghi hoàn tất, quá giờ 15 phút hoặc đã ENDED quá 10 phút (tạo trong 48 giờ): quét
   `ivs/v1/{account}/{channel_id}/` tìm `events/recording-ended.json`, bổ sung các mảnh còn thiếu.
2. Cũng các buổi đó: hỏi IVS `GetStream`. Đang phát thì đặt LIVE; LIVE mà mất tín hiệu liên tục 30
   phút (giáo viên quên bấm) thì kết thúc buổi như API: ENDED, ngắt luồng, xóa stream key. ENDED quá
   30 phút mà vẫn không có bản ghi thì cảnh báo.
   Sau 1 và 2: buổi ENDED, không còn mảnh mở thì chốt RECORDED rồi khởi động execution.
3. Buổi RECORDED mà chưa xử lý quá 5 phút: khởi động execution (tên cố định nên không trùng).
4. Buổi PROCESSING mà execution đã kết thúc: đồng bộ READY/FAILED (bù sự kiện bị lỡ).

Mỗi buổi được sửa ghi một dòng log và cộng vào metric `ReconcilerFixes` (EMF).

Biến môi trường: RECORDINGS_BUCKET, STATE_MACHINE_ARN, cùng biến kết nối DB với dispatcher.
"""

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from uuid import UUID

import handler as base
import status_sync

AUTO_END_AFTER = timedelta(minutes=30)
MISSING_RECORDING_ALERT = (timedelta(minutes=30), timedelta(minutes=40))  # cảnh báo một lần

_CONFIG = Config(connect_timeout=5, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 3})


@cache
def _s3():
    return boto3.client("s3", config=_CONFIG)


@cache
def _ivs():
    return boto3.client("ivs", config=_CONFIG)

@cache
def _ivschat():
    return boto3.client("ivschat", config=_CONFIG)

def _now():
    return datetime.now(timezone.utc)


def channel_prefix(channel_arn):
    """arn:aws:ivs:{region}:{account}:channel/{id} → ivs/v1/{account}/{id}/ (SRS 6.4)."""
    parts = channel_arn.split(":")
    return f"ivs/v1/{parts[4]}/{parts[5].split('/', 1)[1]}/"


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def finished_recordings(bucket, channel_arn):
    """Các mảnh đã ghi xong trên S3: (prefix, started_at, ended_at)."""
    found = []
    paginator = _s3().get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=channel_prefix(channel_arn)):
        for obj in page.get("Contents", []):
            if not obj["Key"].endswith("/events/recording-ended.json"):
                continue
            prefix = obj["Key"][: -len("events/recording-ended.json")]
            meta = {}
            try:
                meta = json.loads(_s3().get_object(Bucket=bucket, Key=obj["Key"])["Body"].read())
            except (ClientError, ValueError):
                pass
            ended = _parse_time(meta.get("recording_ended_at")) or obj["LastModified"]
            found.append((prefix, _parse_time(meta.get("recording_started_at")), ended))
    return found


def stream_is_live(channel_arn):
    try:
        stream = _ivs().get_stream(channelArn=channel_arn)["stream"]
    except ClientError as e:
        if e.response["Error"]["Code"] == "ChannelNotBroadcasting":
            return False, None
        raise
    return stream.get("state") == "LIVE", stream.get("startTime")


def end_broadcast(channel_arn):
    """Giống API khi giáo viên bấm kết thúc: ngắt luồng, xóa stream key."""
    client = _ivs()
    try:
        client.stop_stream(channelArn=channel_arn)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ChannelNotBroadcasting":
            raise
    for page in client.get_paginator("list_stream_keys").paginate(channelArn=channel_arn):
        for key in page["streamKeys"]:
            client.delete_stream_key(arn=key["arn"])


STALE_RECORDING_SQL = """
SELECT id, channel_arn, session_status, live_at, ended_at, stream_online, stream_state_at
FROM sessions
WHERE recording_status IN ('NONE', 'RECORDING') AND channel_arn IS NOT NULL
  AND created_at > now() - interval '48 hours'
  AND (scheduled_at < now() - interval '15 minutes'
       OR (session_status = 'ENDED' AND ended_at < now() - interval '10 minutes'))
ORDER BY created_at
"""


def reconcile_recording(connection, session, bucket):
    """Trường hợp 1 và 2 cho một buổi. Trả danh sách việc đã làm."""
    sid, arn = session["id"], session["channel_arn"]
    fixes = []
    pieces = finished_recordings(bucket, arn)
    live, started = stream_is_live(arn)
    now = _now()
    auto_end = False

    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT * FROM sessions WHERE id = %s FOR UPDATE", (sid,))
        s = cursor.fetchone()
        for prefix, started_at, ended_at in pieces:
            cursor.execute(
                """INSERT INTO session_recordings (session_id, prefix, status, started_at, ended_at)
                   VALUES (%s, %s, 'ENDED', %s, %s)
                   ON CONFLICT (session_id, prefix) DO UPDATE
                       SET status = 'ENDED', ended_at = EXCLUDED.ended_at,
                           started_at = coalesce(session_recordings.started_at, EXCLUDED.started_at)
                   WHERE session_recordings.status = 'RECORDING' RETURNING prefix""",
                (sid, prefix, started_at, ended_at))
            if cursor.fetchone():
                fixes.append("recording_found")
        if "recording_found" in fixes:
            cursor.execute("""UPDATE sessions SET recording_status = 'RECORDING', updated_at = now()
                              WHERE id = %s AND recording_status = 'NONE'""", (sid,))

        if live and s["session_status"] == "SCHEDULED":
            cursor.execute(
                """UPDATE sessions SET session_status = 'LIVE', live_at = coalesce(%s, now()), stream_online = true,
                       stream_state_at = now(), updated_at = now() WHERE id = %s AND session_status = 'SCHEDULED'""",
                (started, sid))
            fixes.append("marked_live")
        elif s["session_status"] == "LIVE" and live and not s["stream_online"]:
            cursor.execute("""UPDATE sessions SET stream_online = true, stream_state_at = now(), updated_at = now()
                              WHERE id = %s""", (sid,))
            fixes.append("signal_back")
        elif s["session_status"] == "LIVE" and not live:
            if s["stream_online"]:
                # Lỡ Stream End: bắt đầu đếm 30 phút từ bây giờ.
                cursor.execute("""UPDATE sessions SET stream_online = false, stream_state_at = now(),
                                      updated_at = now() WHERE id = %s""", (sid,))
                fixes.append("signal_lost")
            else:
                lost_since = s["stream_state_at"] or s["live_at"]
                if lost_since and now - lost_since >= AUTO_END_AFTER:
                    cursor.execute(
                        """UPDATE sessions SET session_status = 'ENDED', ended_at = now(), stream_online = false,
                               updated_at = now() WHERE id = %s AND session_status = 'LIVE'""", (sid,))
                    fixes.append("auto_ended")
                    auto_end = True

        cursor.execute(base.FINALIZE_RECORDING_SQL, {"id": sid})
        final = cursor.fetchone()
        if final:
            fixes.append(f"finalized_{final['recording_status'].lower()}")
        elif (s["session_status"] == "ENDED" and s["ended_at"] and not pieces
              and MISSING_RECORDING_ALERT[0] <= now - s["ended_at"] < MISSING_RECORDING_ALERT[1]):
            base._log({"session_id": str(sid), "message": "recording_missing_after_end",
                       "ended_at": s["ended_at"]}, logging.ERROR)
            fixes.append("recording_missing_alert")

    if auto_end:
        try:
            end_broadcast(arn)
        except Exception as exc:  # noqa: BLE001 - buổi đã ENDED; luồng sót bị dispatcher bỏ qua
            base._log({"session_id": str(sid), "message": "end_broadcast_failed", "error": str(exc)[:300]},
                      logging.ERROR)
    return fixes

CLEANUP_BATCH = 20  # Giới hạn mỗi lần chạy: DeleteChannel/DeleteRoom có hạn mức gọi API.


def _delete_ignoring_missing(call, **kwargs):
    """Xóa một tài nguyên IVS; đã không còn (ResourceNotFound) cũng tính là xong."""
    try:
        call(**kwargs)
        return True, None
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            return True, None
        return False, str(exc)[:300]


def cleanup_recorded_resources(connection):
    """S2.09: xóa kênh IVS và phòng chat của buổi đã RECORDED, đánh dấu ivs_cleaned_at để không gọi lại.

    channel_arn và chat_room_arn giữ nguyên trong DB (API xem lại cần channel_arn); chỉ ivs_cleaned_at đổi.
    Lỗi ở một tài nguyên thì buổi đó chưa được đánh dấu và lần chạy sau thử lại.
    """
    cleaned = {}
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT id, channel_arn, chat_room_arn
            FROM sessions
            WHERE recording_status = 'RECORDED' AND ivs_cleaned_at IS NULL
              AND (channel_arn IS NOT NULL OR chat_room_arn IS NOT NULL)
            ORDER BY recorded_at NULLS FIRST
            LIMIT %s
        """, (CLEANUP_BATCH,))
        sessions = cursor.fetchall()
    connection.commit()

    for session in sessions:
        sid = str(session["id"])
        fixes, ok = [], True
        targets = (
            ("channel", session["channel_arn"], _ivs().delete_channel, {"arn": session["channel_arn"]}),
            ("chat_room", session["chat_room_arn"], _ivschat().delete_room,
             {"identifier": session["chat_room_arn"]}),
        )
        for kind, arn, call, kwargs in targets:
            if not arn:
                continue
            done, error = _delete_ignoring_missing(call, **kwargs)
            if done:
                fixes.append(f"{kind}_deleted")
            else:
                ok = False
                base._log({"session_id": sid, "message": f"{kind}_cleanup_failed", "error": error}, logging.ERROR)
        if ok:
            with connection.cursor() as cursor:
                cursor.execute("UPDATE sessions SET ivs_cleaned_at = now() WHERE id = %s AND ivs_cleaned_at IS NULL",
                               (session["id"],))
            connection.commit()
            cleaned[sid] = fixes
    return cleaned


def cleanup_orphan_channels(connection):
    """Xóa channel SyncStream không còn session tương ứng trong DB."""
    deleted = []
    client = _ivs()
    now = int(time.time())
    grace_period = 60 * 60  # Chờ 1 giờ để tránh race condition khi tạo session.

    paginator = client.get_paginator("list_channels")

    for page in paginator.paginate():
        for channel in page.get("channels", []):
            arn = channel["arn"]

            try:
                response = client.list_tags_for_resource(resourceArn=arn)
                tags = response.get("tags", {})

                if tags.get("project") != "syncstream":
                    continue

                session_id = tags.get("session_id")
                created_at = tags.get("created_at")

                # Không xóa tài nguyên cũ thiếu metadata.
                if not session_id or not created_at:
                    continue

                try:
                    UUID(session_id)
                    created_timestamp = int(created_at)
                except (ValueError, TypeError):
                    continue

                if now - created_timestamp < grace_period:
                    continue

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT 1 FROM sessions WHERE id = %s",
                        (session_id,),
                    )
                    exists = cursor.fetchone()

                if exists:
                    continue

                client.delete_channel(arn=arn)
                deleted.append(session_id)

                base._log({
                    "session_id": session_id,
                    "message": "orphan_channel_deleted",
                    "channel_arn": arn,
                })

            except ClientError as exc:
                if exc.response["Error"]["Code"] == "ResourceNotFoundException":
                    continue

                base._log({
                    "message": "orphan_channel_cleanup_failed",
                    "channel_arn": arn,
                    "error": str(exc)[:300],
                }, logging.ERROR)

    connection.commit()
    return deleted

def handler(event, context):
    bucket = os.environ["RECORDINGS_BUCKET"]
    connection = base._get_connection()
    fixed = {}

    def note(session_id, what):
        if what:
            fixed.setdefault(str(session_id), []).extend(what)

    try:
        with connection.cursor() as cursor:
            cursor.execute(STALE_RECORDING_SQL)
            stale = cursor.fetchall()
        connection.commit()
        for session in stale:  # Trường hợp 1, 2
            try:
                note(session["id"], reconcile_recording(connection, session, bucket))
            except Exception as exc:  # noqa: BLE001 - một buổi lỗi không chặn các buổi khác
                base._log({"session_id": str(session["id"]), "message": "reconcile_failed",
                           "error_type": type(exc).__name__, "error": str(exc)[:300]}, logging.ERROR)

        with connection.cursor() as cursor:  # Trường hợp 3 (kể cả buổi vừa chốt ở trên)
            cursor.execute("""SELECT id FROM sessions WHERE recording_status = 'RECORDED'
                                AND processing_status = 'NOT_STARTED'
                                AND coalesce(recorded_at, updated_at) < now() - interval '5 minutes'""")
            pending = {r["id"] for r in cursor.fetchall()}
        connection.commit()
        pending |= {s["id"] for s in stale if any(f.startswith("finalized_recorded") for f in fixed.get(str(s["id"]), []))}
        for sid in pending:
            if base.start_pipeline(connection, sid, {"message_source": "reconciler"}):
                note(sid, ["execution_started"])

        with connection.cursor() as cursor:  # Trường hợp 4
            cursor.execute("""SELECT id, execution_arn FROM sessions
                              WHERE processing_status = 'PROCESSING' AND execution_arn IS NOT NULL""")
            processing = cursor.fetchall()
        connection.commit()
        for row in processing:
            description = status_sync._stepfunctions().describe_execution(executionArn=row["execution_arn"])
            if description["status"] != "RUNNING":
                note(row["id"], status_sync.sync_execution(connection, row["execution_arn"], description)
                     and ["execution_synced"])
    except Exception:
        base._discard_connection()
        raise

    # S2.09: dọn kênh và phòng chat là việc thường lệ, không phải "sửa" buổi kẹt: ghi log riêng và không cộng vào
    # ReconcilerFixes (metric đó có alarm gửi email khi > 0). Lỗi dọn không làm hỏng lần đối soát.
    cleanup = {}
    try:
        cleanup["recorded"] = cleanup_recorded_resources(connection)
    except Exception as exc:  # noqa: BLE001
        base._discard_connection()
        base._log({"message": "recorded_resource_cleanup_failed", "error": str(exc)[:300]}, logging.ERROR)
    try:
        cleanup["orphan_channels"] = cleanup_orphan_channels(base._get_connection())
    except Exception as exc:  # noqa: BLE001
        base._discard_connection()
        base._log({"message": "orphan_channel_cleanup_failed", "error": str(exc)[:300]}, logging.ERROR)
    if any(cleanup.values()):
        base._log({"message": "ivs_cleanup", **cleanup})

    for session_id, what in fixed.items():
        base._log({"session_id": session_id, "message": "reconciler_fixed", "fixes": what})
    # Embedded Metric Format: số buổi phải sửa trong lần chạy (Kiến trúc mục 8, alarm khi > 0).
    print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{
        "Namespace": "SyncStream/Pipeline", "Dimensions": [[]],
        "Metrics": [{"Name": "ReconcilerFixes", "Unit": "Count"}]}]}, "ReconcilerFixes": len(fixed)}))
    return {"checked": len(stale), "fixed": fixed, "cleanup": cleanup}
