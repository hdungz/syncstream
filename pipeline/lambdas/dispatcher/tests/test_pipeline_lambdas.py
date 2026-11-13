"""publish (S2.04), status-sync và reconciler (S2.05) trên PostgreSQL 17 thật; AWS là bản giả."""

import importlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone

import pytest
from botocore.exceptions import ClientError

from conftest import DISPATCHER_DIR, STATE_MACHINE_ARN, FakeStepFunctions

ACCOUNT, CHANNEL_ID = "123456789012", "AbCdef1G2hij"
CHANNEL_ARN = f"arn:aws:ivs:us-west-2:{ACCOUNT}:channel/{CHANNEL_ID}"
PREFIX = f"ivs/v1/{ACCOUNT}/{CHANNEL_ID}/2026/11/11/9/0/rec1/"


@pytest.fixture
def lambdas(dispatcher, monkeypatch, session_row):
    """Nạp publish, status_sync, reconciler như trong gói Lambda (cùng thư mục với handler.py)."""
    monkeypatch.syspath_prepend(str(DISPATCHER_DIR))
    for name in ("handler", "publish", "status_sync", "reconciler"):
        sys.modules.pop(name, None)
    mods = {name: importlib.import_module(name) for name in ("handler", "publish", "status_sync", "reconciler")}
    sfn = FakeStepFunctions()
    monkeypatch.setenv("STATE_MACHINE_ARN", STATE_MACHINE_ARN)
    monkeypatch.setenv("RECORDINGS_BUCKET", "bucket")
    monkeypatch.setattr(mods["handler"], "_stepfunctions", lambda: sfn)
    monkeypatch.setattr(mods["status_sync"], "_stepfunctions", lambda: sfn)

    s3, ivs, ivschat = FakeS3(), FakeIvs(), FakeIvsChat()
    monkeypatch.setattr(mods["publish"], "_s3", lambda: s3)
    monkeypatch.setattr(mods["reconciler"], "_s3", lambda: s3)
    monkeypatch.setattr(mods["reconciler"], "_ivs", lambda: ivs)
    monkeypatch.setattr(mods["reconciler"], "_ivschat", lambda: ivschat)
    row = session_row
    row.db.execute("UPDATE sessions SET channel_arn = %s WHERE id = %s", (CHANNEL_ARN, row.id))
    yield type("L", (), {**mods, "sfn": sfn, "s3": s3, "ivs": ivs, "ivschat": ivschat, "row": row, "id": row.id})
    mods["handler"]._discard_connection()
    for name in mods:
        sys.modules.pop(name, None)


class FakeS3:
    def __init__(self):
        self.objects = {}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def get_paginator(self, name):
        objects = self.objects

        class Paginator:
            def paginate(self, Bucket, Prefix):
                yield {"Contents": [{"Key": k, "LastModified": datetime(2026, 11, 11, tzinfo=timezone.utc)}
                                    for k in sorted(objects) if k.startswith(Prefix)]}
        return Paginator()

class FakeIvs:
    def __init__(self):
        self.live, self.stopped, self.deleted_keys = False, [], []
        self.channels = []
        self.tags = {}
        self.deleted_channels = []

    def get_stream(self, channelArn):
        if not self.live:
            raise ClientError(
                {"Error": {"Code": "ChannelNotBroadcasting", "Message": ""}},
                "GetStream",
            )
        return {
            "stream": {
                "state": "LIVE",
                "startTime": datetime(2026, 11, 11, 9, tzinfo=timezone.utc),
            }
        }

    def stop_stream(self, channelArn):
        self.stopped.append(channelArn)

    def get_paginator(self, name):
        client = self

        class Paginator:
            def paginate(self, **kwargs):
                if name == "list_stream_keys":
                    yield {"streamKeys": [{"arn": "arn:key/1"}]}
                elif name == "list_channels":
                    yield {"channels": client.channels}

        return Paginator()

    def delete_stream_key(self, arn):
        self.deleted_keys.append(arn)

    def delete_channel(self, arn):
        if arn in self.deleted_channels:
            raise ClientError(
                {
                    "Error": {
                        "Code": "ResourceNotFoundException",
                        "Message": "Channel not found",
                    }
                },
                "DeleteChannel",
            )

        self.deleted_channels.append(arn)

    def list_tags_for_resource(self, resourceArn):
        return {"tags": self.tags.get(resourceArn, {})}


class FakeIvsChat:
    def __init__(self):
        self.deleted_rooms = []

    def delete_room(self, identifier):
        if identifier in self.deleted_rooms:
            raise ClientError(
                {
                    "Error": {
                        "Code": "ResourceNotFoundException",
                        "Message": "Room not found",
                    }
                },
                "DeleteRoom",
            )

        self.deleted_rooms.append(identifier)


def snap(L):
    return L.row.db.execute("SELECT * FROM sessions WHERE id = %s", (L.id,)).fetchone()


def setcols(L, **cols):
    sets = ", ".join(f"{k} = %s" for k in cols)
    L.row.db.execute(f"UPDATE sessions SET {sets} WHERE id = %s", (*cols.values(), L.id))


def ago(minutes):
    return datetime.now(timezone.utc) - timedelta(minutes=minutes)


# ---------------- S2.04 publish ----------------

def put_derived(L, chunks=4):
    t = {"session_id": str(L.id), "duration_s": chunks * 30.0,
         "chunks": [{"no": i, "start_s": i * 30.0, "end_s": i * 30 + 29.5, "text": f"Đệ quy phần {i}"} for i in range(chunks)]}
    s = {"summary": "Buổi học về đệ quy.", "chapters": [{"title": "Mở đầu", "start_chunk": 0},
                                                       {"title": "Ví dụ", "start_chunk": 2}]}
    L.s3.objects[f"derived/{L.id}/transcript.json"] = json.dumps(t).encode()
    L.s3.objects[f"derived/{L.id}/summary.json"] = json.dumps(s).encode()


def test_publish_writes_everything_and_is_rerunnable(lambdas):
    L = lambdas
    setcols(L, session_status="ENDED", recording_status="RECORDED", processing_status="PROCESSING")
    put_derived(L)
    assert L.publish.handler({"session_id": str(L.id)}, None) == {"chunks": 4, "chapters": 2}
    s = snap(L)
    assert (s["processing_status"], s["summary"], s["duration_s"]) == ("READY", "Buổi học về đệ quy.", 120.0)
    ready_at = s["ready_at"]
    chapters = L.row.db.execute("SELECT ord, title, start_s FROM chapters WHERE session_id = %s ORDER BY ord",
                                (L.id,)).fetchall()
    assert chapters == [{"ord": 0, "title": "Mở đầu", "start_s": 0.0}, {"ord": 1, "title": "Ví dụ", "start_s": 60.0}]
    # Chạy lại (retry/Redrive): không tạo dòng trùng, không đổi mốc READY.
    put_derived(L, chunks=3)
    L.publish.handler({"session_id": str(L.id)}, None)
    assert L.row.db.execute("SELECT count(*) AS n FROM transcript_chunks WHERE session_id = %s",
                            (L.id,)).fetchone()["n"] == 3
    assert snap(L)["ready_at"] == ready_at
    # Tìm kiếm full-text (không dấu) thấy đoạn vừa ghi.
    hit = L.row.db.execute("""SELECT no FROM transcript_chunks WHERE session_id = %s
                              AND tsv @@ plainto_tsquery('simple', public.f_unaccent('de quy phan 1'))""",
                           (L.id,)).fetchall()
    assert hit == [{"no": 1}]


def test_publish_rejects_chapter_without_chunk(lambdas):
    L = lambdas
    put_derived(L)
    bad = {"summary": "x", "chapters": [{"title": "a", "start_chunk": 0}, {"title": "b", "start_chunk": 9}]}
    L.s3.objects[f"derived/{L.id}/summary.json"] = json.dumps(bad).encode()
    with pytest.raises(ValueError):
        L.publish.handler({"session_id": str(L.id)}, None)
    assert L.row.db.execute("SELECT count(*) AS n FROM transcript_chunks WHERE session_id = %s",
                            (L.id,)).fetchone()["n"] == 0  # Transaction đã rollback.


def test_publish_db_error_is_retryable(lambdas, monkeypatch):
    import psycopg
    L = lambdas
    put_derived(L)

    def broken():
        raise psycopg.OperationalError("connection refused")
    monkeypatch.setattr(L.handler, "_get_connection", broken)
    with pytest.raises(L.publish.DatabaseUnavailable):
        L.publish.handler({"session_id": str(L.id)}, None)


# ---------------- S2.05 status-sync ----------------

def execution(L, rerun=0):
    name = f"ss-{L.id}" + (f"-r{rerun}" if rerun else "")
    return STATE_MACHINE_ARN.replace(":stateMachine:", ":execution:") + ":" + name


def sync_event(arn, status):
    return {"detail-type": "Step Functions Execution Status Change", "source": "aws.states",
            "detail": {"executionArn": arn, "status": status}}


def history(*states):
    events = [{"type": "TaskStateEntered", "stateEnteredEventDetails": {"name": s}} for s in states]
    return {"events": list(reversed(events)) + []}


def test_status_sync_failed_records_step_and_redrive_resets(lambdas):
    L = lambdas
    arn = execution(L)
    setcols(L, recording_status="RECORDED", processing_status="PROCESSING", execution_arn=arn)
    L.sfn.describe_execution = lambda executionArn: {"status": "FAILED", "error": "TranscriptionJobFailed",
                                                     "cause": "bad audio"}
    L.sfn.get_execution_history = lambda **kw: history("EXTRACT_AUDIO", "TRANSCRIBE", "TRANSCRIBE_CHECK",
                                                       "TRANSCRIBE_WAIT", "TRANSCRIBE")
    # Sự kiện nói RUNNING (đến muộn) nhưng execution thực tế đã FAILED: tin DescribeExecution.
    L.status_sync.handler(sync_event(arn, "RUNNING"), None)
    s = snap(L)
    assert (s["processing_status"], s["failed_step"]) == ("FAILED", "TRANSCRIBE")
    assert "TranscriptionJobFailed bad audio" == s["failure_reason"] and s["failed_at"]
    # Redrive: execution chạy lại → PROCESSING, xóa lỗi.
    L.sfn.describe_execution = lambda executionArn: {"status": "RUNNING"}
    L.status_sync.handler(sync_event(arn, "RUNNING"), None)
    s = snap(L)
    assert (s["processing_status"], s["failed_step"], s["failure_reason"]) == ("PROCESSING", None, None)
    # Thành công: xác nhận READY.
    L.sfn.describe_execution = lambda executionArn: {"status": "SUCCEEDED"}
    L.status_sync.handler(sync_event(arn, "SUCCEEDED"), None)
    assert snap(L)["processing_status"] == "READY"
    # Sự kiện FAILED cũ đến sau cùng không kéo READY lùi lại.
    L.sfn.describe_execution = lambda executionArn: {"status": "FAILED"}
    assert L.status_sync.handler(sync_event(arn, "FAILED"), None) == {"changed": []}
    assert snap(L)["processing_status"] == "READY"


def test_status_sync_ignores_older_execution(lambdas):
    L = lambdas
    setcols(L, processing_status="PROCESSING", execution_arn=execution(L, rerun=1))
    L.sfn.describe_execution = lambda executionArn: {"status": "FAILED"}
    L.sfn.get_execution_history = lambda **kw: history("SUMMARIZE")
    assert L.status_sync.handler(sync_event(execution(L), "FAILED"), None) == {"changed": []}
    assert snap(L)["processing_status"] == "PROCESSING"


def test_status_sync_ignores_unrelated_executions(lambdas):
    L = lambdas
    other = STATE_MACHINE_ARN.replace(":stateMachine:", ":execution:") + ":manual-test"
    assert L.status_sync.handler(sync_event(other, "FAILED"), None) == {"changed": []}


# ---------------- S2.05 reconciler ----------------

def recording_ended(L, prefix=PREFIX, ended="2026-11-11T09:40:00Z"):
    L.s3.objects[prefix + "events/recording-ended.json"] = json.dumps(
        {"recording_started_at": "2026-11-11T09:00:00Z", "recording_ended_at": ended}).encode()


def test_reconciler_case1_rules_disabled_before_broadcast(lambdas):
    """E2c: mọi rule bị tắt, buổi vẫn SCHEDULED; giáo viên đã bấm kết thúc."""
    L = lambdas
    setcols(L, scheduled_at=ago(60), session_status="ENDED", ended_at=ago(12))
    recording_ended(L)
    result = L.reconciler.handler({}, None)
    s = snap(L)
    assert (s["recording_status"], s["recording_prefix"]) == ("RECORDED", PREFIX)
    assert s["processing_status"] == "PROCESSING"  # Khởi động ngay, không chờ thêm 5 phút.
    assert json.loads(L.sfn.calls[0]["input"])["recording_prefixes"] == [PREFIX]
    assert set(result["fixed"][str(L.id)]) >= {"recording_found", "finalized_recorded", "execution_started"}
    # Chạy lại không làm gì thêm.
    assert L.reconciler.handler({}, None)["fixed"] == {}
    assert len(L.sfn.calls) == 1


def test_reconciler_case2_marks_live_when_stream_start_missed(lambdas):
    L = lambdas
    setcols(L, scheduled_at=ago(20))
    L.ivs.live = True
    L.reconciler.handler({}, None)
    s = snap(L)
    assert (s["session_status"], s["stream_online"]) == ("LIVE", True)
    assert s["live_at"] == datetime(2026, 11, 11, 9, tzinfo=timezone.utc)


def test_reconciler_case2_auto_ends_after_30_minutes_without_stream(lambdas):
    L = lambdas
    setcols(L, scheduled_at=ago(90), session_status="LIVE", live_at=ago(90), recording_status="RECORDING",
            stream_online=False, stream_state_at=ago(31))
    L.row.db.execute("""INSERT INTO session_recordings (session_id, prefix, status, started_at)
                        VALUES (%s, %s, 'RECORDING', %s)""", (L.id, PREFIX, ago(90)))
    recording_ended(L)
    L.reconciler.handler({}, None)
    s = snap(L)
    assert (s["session_status"], s["recording_status"], s["processing_status"]) == ("ENDED", "RECORDED", "PROCESSING")
    assert L.ivs.stopped == [CHANNEL_ARN] and L.ivs.deleted_keys == ["arn:key/1"]


def test_reconciler_case2_keeps_session_within_30_minutes(lambdas):
    L = lambdas
    setcols(L, scheduled_at=ago(90), session_status="LIVE", live_at=ago(90),
            stream_online=False, stream_state_at=ago(20))
    L.reconciler.handler({}, None)
    assert snap(L)["session_status"] == "LIVE"
    assert L.ivs.stopped == []


def test_reconciler_case2_missed_stream_end_starts_clock(lambdas):
    L = lambdas
    setcols(L, scheduled_at=ago(90), session_status="LIVE", live_at=ago(90),
            stream_online=True, stream_state_at=ago(80))
    L.reconciler.handler({}, None)
    s = snap(L)
    assert (s["session_status"], s["stream_online"]) == ("LIVE", False)  # Chưa kết thúc ngay.
    assert s["stream_state_at"] > ago(1)


def test_reconciler_case3_starts_forgotten_pipeline(lambdas):
    L = lambdas
    setcols(L, session_status="ENDED", recording_status="RECORDED", recorded_at=ago(6), recording_prefix=PREFIX)
    L.row.db.execute("""INSERT INTO session_recordings (session_id, prefix, status, started_at, ended_at)
                        VALUES (%s, %s, 'ENDED', %s, %s)""", (L.id, PREFIX, ago(30), ago(6)))
    L.reconciler.handler({}, None)
    assert snap(L)["processing_status"] == "PROCESSING"
    assert [c["name"] for c in L.sfn.calls] == [f"ss-{L.id}"]


def test_reconciler_case3_waits_5_minutes(lambdas):
    L = lambdas
    setcols(L, session_status="ENDED", recording_status="RECORDED", recorded_at=ago(2), recording_prefix=PREFIX)
    L.row.db.execute("""INSERT INTO session_recordings (session_id, prefix, status, started_at, ended_at)
                        VALUES (%s, %s, 'ENDED', %s, %s)""", (L.id, PREFIX, ago(30), ago(2)))
    L.reconciler.handler({}, None)
    assert L.sfn.calls == []  # Dispatcher hoặc API đang khởi động; chưa cần bù.


def test_reconciler_case4_syncs_missed_terminal_status(lambdas):
    L = lambdas
    setcols(L, session_status="ENDED", recording_status="RECORDED", processing_status="PROCESSING",
            execution_arn=execution(L))
    L.sfn.describe_execution = lambda executionArn: {"status": "TIMED_OUT"}
    L.sfn.get_execution_history = lambda **kw: history("EXTRACT_AUDIO", "TRANSCRIBE", "SUMMARIZE")
    L.reconciler.handler({}, None)
    s = snap(L)
    assert (s["processing_status"], s["failed_step"]) == ("FAILED", "SUMMARIZE")


def test_reconciler_emits_metric(lambdas, capsys):
    lambdas.reconciler.handler({}, None)
    assert '"ReconcilerFixes": 0' in capsys.readouterr().out
# ---------------- S2.09 IVS cleanup ----------------

def test_cleanup_recorded_session_deletes_channel_and_chat_room(lambdas):
    L = lambdas
    room_arn = "arn:aws:ivschat:us-west-2:123456789012:room/test-room"

    setcols(
        L,
        recording_status="RECORDED",
        chat_room_arn=room_arn,
    )

    cleaned = L.reconciler.cleanup_recorded_resources(L.row.db)

    assert L.ivs.deleted_channels == [CHANNEL_ARN]
    assert L.ivschat.deleted_rooms == [room_arn]
    assert str(L.id) in cleaned
    assert "channel_deleted" in cleaned[str(L.id)]
    assert "chat_room_deleted" in cleaned[str(L.id)]


def test_cleanup_does_not_delete_resources_before_recorded(lambdas):
    L = lambdas
    room_arn = "arn:aws:ivschat:us-west-2:123456789012:room/test-room"

    setcols(
        L,
        recording_status="RECORDING",
        chat_room_arn=room_arn,
    )

    cleaned = L.reconciler.cleanup_recorded_resources(L.row.db)

    assert cleaned == {}
    assert L.ivs.deleted_channels == []
    assert L.ivschat.deleted_rooms == []

# ---------------- S2.09 orphan channel cleanup ----------------

def test_cleanup_deletes_old_orphan_channel(lambdas):
    L = lambdas
    orphan_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    orphan_arn = f"arn:aws:ivs:us-west-2:123456789012:channel/orphan"

    L.ivs.channels = [{"arn": orphan_arn}]
    L.ivs.tags[orphan_arn] = {
        "project": "syncstream",
        "session_id": orphan_id,
        "created_at": str(int(ago(120).timestamp())),
    }

    deleted = L.reconciler.cleanup_orphan_channels(L.row.db)

    assert deleted == [orphan_id]
    assert L.ivs.deleted_channels == [orphan_arn]


def test_cleanup_keeps_channel_used_by_existing_session(lambdas):
    L = lambdas

    L.ivs.channels = [{"arn": CHANNEL_ARN}]
    L.ivs.tags[CHANNEL_ARN] = {
        "project": "syncstream",
        "session_id": str(L.id),
        "created_at": str(int(ago(120).timestamp())),
    }

    deleted = L.reconciler.cleanup_orphan_channels(L.row.db)

    assert deleted == []
    assert L.ivs.deleted_channels == []


def test_cleanup_keeps_young_or_unmanaged_channels(lambdas):
    L = lambdas
    young_arn = "arn:aws:ivs:us-west-2:123456789012:channel/young"
    unmanaged_arn = "arn:aws:ivs:us-west-2:123456789012:channel/unmanaged"

    L.ivs.channels = [
        {"arn": young_arn},
        {"arn": unmanaged_arn},
    ]

    L.ivs.tags[young_arn] = {
        "project": "syncstream",
        "session_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "created_at": str(int(ago(10).timestamp())),
    }

    L.ivs.tags[unmanaged_arn] = {
        "project": "another-project",
    }

    deleted = L.reconciler.cleanup_orphan_channels(L.row.db)

    assert deleted == []
    assert L.ivs.deleted_channels == []

def test_cleanup_marks_session_and_does_not_delete_again(lambdas):
    """Lần chạy sau không gọi DeleteChannel/DeleteRoom lại cho buổi đã dọn (ivs_cleaned_at)."""
    L = lambdas
    room_arn = "arn:aws:ivschat:us-west-2:123456789012:room/test-room"
    setcols(L, recording_status="RECORDED", chat_room_arn=room_arn)

    L.reconciler.cleanup_recorded_resources(L.row.db)
    assert snap(L)["ivs_cleaned_at"] is not None
    assert snap(L)["channel_arn"] == CHANNEL_ARN  # Giữ lại cho API xem lại.

    assert L.reconciler.cleanup_recorded_resources(L.row.db) == {}
    assert L.ivs.deleted_channels == [CHANNEL_ARN]
    assert L.ivschat.deleted_rooms == [room_arn]


def test_cleanup_is_not_counted_as_reconciler_fix(lambdas, capsys):
    """Dọn kênh là việc thường lệ: không cộng vào ReconcilerFixes (metric có alarm gửi email khi > 0)."""
    L = lambdas
    setcols(L, recording_status="RECORDED", processing_status="READY",
            chat_room_arn="arn:aws:ivschat:us-west-2:123456789012:room/test-room")

    result = L.reconciler.handler({}, None)

    assert result["fixed"] == {}
    assert str(L.id) in result["cleanup"]["recorded"]
    assert '"ReconcilerFixes": 0' in capsys.readouterr().out
