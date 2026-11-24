from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
import os
from unittest.mock import Mock
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
import pytest

from conftest import load_dispatcher


PREFIX = "ivs/v1/123456789012/AbCdef1G2hij/2020/6/23/20/12/j8Z9O91ndcVs"


def event(arn, action, *, prefix=PREFIX, time="2020-06-24T07:51:32Z"):
    """AWS EventBridge examples, with unique IDs and the documented detail keys."""
    recording = action.startswith("Recording")
    detail = {
        "channel_name": "Your Channel",
        "stream_id": "st-1A2b3c4D5e6F78ghij9Klmn",
    }
    if recording:
        detail.update({
            "recording_status": action,
            "recording_status_reason": "ValidationException" if action.endswith("Failure") else "",
            "recording_s3_bucket_name": "r2s3-dev-channel-1-recordings",
            "recording_s3_key_prefix": "" if action == "Recording Start Failure" else prefix,
            "recording_duration_ms": 99370264 if action == "Recording End" else 0,
            "recording_session_id": "a6RfV23ES97iyfoQ",
        })
        if action == "Recording End":
            detail["recording_session_stream_ids"] = [detail["stream_id"]]
    else:
        detail["event_name"] = action
    return {
        "version": "0", "id": str(uuid4()),
        "detail-type": "IVS Recording State Change" if recording else "IVS Stream State Change",
        "source": "aws.ivs", "account": "123456789012",
        "time": time, "region": "us-west-2",
        "resources": [arn], "detail": detail,
    }


def snapshot(row):
    return row.db.execute("SELECT * FROM sessions WHERE id = %s", (row.id,)).fetchone()


def dispatch(row, action, **kwargs):
    return row.dispatcher.handler(event(row.arn, action, **kwargs), None)


T0 = datetime(2020, 6, 24, 7, 51, 32, tzinfo=timezone.utc)


def at(minutes):
    return f"2020-06-24T{7 + (51 + minutes) // 60:02d}:{(51 + minutes) % 60:02d}:32Z"


def recordings(row):
    return row.db.execute(
        "SELECT prefix, status FROM session_recordings WHERE session_id = %s ORDER BY prefix", (row.id,),
    ).fetchall()


def teacher_ends(row):
    """Giống POST /sessions/{id}/end của API: đặt ENDED rồi thử chốt ghi hình."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as db:
        db.execute("""UPDATE sessions SET session_status = 'ENDED', ended_at = now(),
                          stream_online = false, updated_at = now()
                      WHERE id = %s AND session_status IN ('SCHEDULED', 'LIVE')""", (row.id,))
        db.execute(row.dispatcher.FINALIZE_RECORDING_SQL, {"id": row.id})


def test_normal_flow(session_row, caplog):
    row = session_row
    assert dispatch(row, "Stream Start")["changed"] == ["session_status", "live_at", "stream_online", "updated_at"]
    live = snapshot(row)
    assert (live["session_status"], live["stream_online"], live["live_at"]) == ("LIVE", True, T0)
    dispatch(row, "Recording Start")
    assert snapshot(row)["recording_status"] == "RECORDING"
    assert recordings(row) == [{"prefix": PREFIX + "/", "status": "RECORDING"}]
    dispatch(row, "Stream End", time=at(10))
    # Mất tín hiệu không kết thúc buổi: chỉ giáo viên kết thúc.
    dropped = snapshot(row)
    assert (dropped["session_status"], dropped["stream_online"]) == ("LIVE", False)
    teacher_ends(row)
    ended = snapshot(row)
    assert (ended["session_status"], ended["recording_status"]) == ("ENDED", "RECORDING")
    dispatch(row, "Recording End", time=at(11))
    recorded = snapshot(row)
    assert recorded["recording_status"] == "RECORDED"
    assert recorded["recording_prefix"] == PREFIX + "/"
    assert recorded["recorded_at"] == datetime(2020, 6, 24, 8, 2, 32, tzinfo=timezone.utc)
    assert recorded["processing_status"] == "NOT_STARTED"  # Chưa cấu hình state machine.
    logs = [json.loads(record.message) for record in caplog.records]
    assert len(logs) == 5  # Một dòng log cho mỗi sự kiện, thêm một dòng cho lần khởi động pipeline.
    assert logs[-1]["message"] == "would_start_execution"
    assert logs[-1]["execution_name"] == f"ss-{row.id}"
    assert all(log["session_id"] == str(row.id) for log in logs)


def test_drop_and_reconnect_keeps_session_live(session_row):
    row = session_row
    dispatch(row, "Stream Start", time=at(0))
    dispatch(row, "Stream End", time=at(5))
    assert snapshot(row)["stream_online"] is False
    assert dispatch(row, "Stream Start", time=at(6))["changed"] == ["stream_online", "updated_at"]
    stored = snapshot(row)
    assert (stored["session_status"], stored["stream_online"]) == ("LIVE", True)
    assert stored["live_at"] == T0  # Đồng hồ trực tiếp không đặt lại khi phát lại.


def test_late_stream_event_does_not_override_newer_state(session_row):
    row = session_row
    dispatch(row, "Stream Start", time=at(0))
    dispatch(row, "Stream End", time=at(5))
    dispatch(row, "Stream Start", time=at(6))
    assert dispatch(row, "Stream End", time=at(5))["changed"] == []  # Sự kiện cũ đến muộn.
    assert snapshot(row)["stream_online"] is True


def test_stream_events_after_teacher_end_are_ignored(session_row):
    row = session_row
    dispatch(row, "Stream Start", time=at(0))
    teacher_ends(row)
    before = snapshot(row)
    for action in ("Stream Start", "Stream End"):
        assert dispatch(row, action, time=at(30))["changed"] == []
    assert snapshot(row) == before


def test_several_recordings_wait_for_teacher(session_row, caplog):
    row = session_row
    dispatch(row, "Stream Start", time=at(0))
    first, second = PREFIX, PREFIX + "-second"
    dispatch(row, "Recording Start", prefix=first, time=at(0))
    dispatch(row, "Recording End", prefix=first, time=at(5))
    dispatch(row, "Recording Start", prefix=second, time=at(10))
    dispatch(row, "Recording End", prefix=second, time=at(20))
    # Các mảnh đã đóng nhưng giáo viên chưa kết thúc: chưa RECORDED, chưa chạy pipeline.
    assert snapshot(row)["recording_status"] == "RECORDING"
    assert not any("would_start_execution" in r.message for r in caplog.records)
    assert recordings(row) == [{"prefix": first + "/", "status": "ENDED"},
                               {"prefix": second + "/", "status": "ENDED"}]
    teacher_ends(row)
    stored = snapshot(row)
    assert stored["recording_status"] == "RECORDED"
    assert stored["recording_prefix"] == first + "/"  # Mảnh đầu tiên theo thời gian.
    assert stored["recorded_at"] == datetime(2020, 6, 24, 8, 11, 32, tzinfo=timezone.utc)


def test_duplicate_recording_end_is_noop(session_row, sfn):
    row = session_row
    dispatch(row, "Recording Start")
    teacher_ends(row)
    original = event(row.arn, "Recording End")
    row.dispatcher.handler(original, None)
    before = snapshot(row)
    assert before["recording_status"] == "RECORDED"
    assert row.dispatcher.handler(deepcopy(original), None)["changed"] == []
    # Dấu / cuối và ID EventBridge mới vẫn là cùng một mảnh.
    assert dispatch(row, "Recording End", prefix=PREFIX + "/")["changed"] == []
    assert snapshot(row) == before
    assert before["processing_status"] == "PROCESSING"
    assert [c["name"] for c in sfn.calls] == [f"ss-{row.id}"]  # Sự kiện trùng không khởi động lại.


def test_recording_end_before_start_does_not_regress(session_row):
    row = session_row
    dispatch(row, "Recording End", time=at(5))
    assert snapshot(row)["recording_status"] == "RECORDING"
    dispatch(row, "Recording Start", time=at(0))  # Chỉ bổ sung started_at, không mở lại mảnh.
    assert recordings(row) == [{"prefix": PREFIX + "/", "status": "ENDED"}]
    teacher_ends(row)
    assert snapshot(row)["recording_status"] == "RECORDED"


@pytest.mark.parametrize("action", ["Recording Start Failure", "Recording End Failure"])
def test_only_failures_end_as_recording_failed(session_row, caplog, action):
    row = session_row
    dispatch(row, "Stream Start")
    dispatch(row, action)
    assert caplog.records[-1].levelno == logging.ERROR
    assert json.loads(caplog.records[-1].message)["recording_status_reason"] == "ValidationException"
    assert snapshot(row)["recording_status"] == "RECORDING"
    teacher_ends(row)
    failed = snapshot(row)
    assert failed["recording_status"] == "RECORDING_FAILED"
    assert failed["recording_prefix"] is None and failed["recorded_at"] is None


def test_failed_piece_does_not_hide_good_piece(session_row):
    row = session_row
    dispatch(row, "Recording End", prefix=PREFIX, time=at(5))
    dispatch(row, "Recording End Failure", prefix=PREFIX + "-broken", time=at(9))
    teacher_ends(row)
    stored = snapshot(row)
    assert (stored["recording_status"], stored["recording_prefix"]) == ("RECORDED", PREFIX + "/")


def test_piece_after_recorded_is_kept_but_status_unchanged(session_row, sfn):
    row = session_row
    dispatch(row, "Recording End")
    teacher_ends(row)
    before = snapshot(row)
    result = dispatch(row, "Recording End", prefix=PREFIX + "-late")
    assert "recordings" in result["changed"]
    after = snapshot(row)
    assert after["recording_status"] == before["recording_status"] == "RECORDED"
    assert after["recording_prefix"] == before["recording_prefix"]
    assert len(recordings(row)) == 2
    # Pipeline chưa khởi động lúc chốt (API giả lập ở đây không gọi Step Functions), nên lần khởi
    # động đầu tiên gom luôn mảnh đến muộn; sau đó không khởi động lại.
    assert len(sfn.calls) == 1 and len(json.loads(sfn.calls[0]["input"])["recording_prefixes"]) == 2
    dispatch(row, "Recording End", prefix=PREFIX + "-later")
    assert len(sfn.calls) == 1


def test_unknown_channel_is_noop(session_row, caplog):
    row = session_row
    before = snapshot(row)
    result = row.dispatcher.handler(event(row.arn + "-unknown", "Recording End"), None)
    assert result["session_id"] is None
    assert result["changed"] == []
    assert json.loads(caplog.records[-1].message)["message"] == "unknown_channel"
    assert snapshot(row) == before


def test_invalid_recording_rolls_back_and_connection_is_reusable(session_row):
    row = session_row
    before = snapshot(row)
    with pytest.raises(ValueError, match="recording_s3_key_prefix"):
        dispatch(row, "Recording End", prefix="")
    assert snapshot(row) == before
    assert dispatch(row, "Recording End")["changed"]


def test_transaction_rolls_back_on_failure(session_row, monkeypatch):
    row = session_row
    teacher_ends(row)
    before = snapshot(row)
    transition = row.dispatcher._transition

    def fail_after_updates(*args):
        transition(*args)
        raise RuntimeError("Simulated failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(row.dispatcher, "_transition", fail_after_updates)
        with pytest.raises(RuntimeError, match="before commit"):
            dispatch(row, "Recording End")
    assert snapshot(row) == before
    assert recordings(row) == []
    assert dispatch(row, "Recording End")["changed"]


def test_ten_concurrent_recording_ends_change_row_once(session_row):
    row = session_row
    dispatch(row, "Recording Start")
    teacher_ends(row)
    incoming = event(row.arn, "Recording End")

    def invoke(_):
        # Mỗi môi trường Lambda một module và một kết nối, như trên AWS.
        instance = load_dispatcher()
        try:
            return instance.handler(deepcopy(incoming), None)
        finally:
            instance._discard_connection()

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(invoke, range(10)))
    assert sum("recorded_at" in result["changed"] for result in results) == 1
    assert snapshot(row)["recording_status"] == "RECORDED"


def test_reuse_and_reconnect_closed_connection(session_row):
    row = session_row
    dispatch(row, "Stream Start")
    first = row.dispatcher._connection
    assert not first.autocommit
    dispatch(row, "Recording Start")
    assert row.dispatcher._connection is first
    first.close()
    dispatch(row, "Recording End")
    assert row.dispatcher._connection is not first
    assert recordings(row) == [{"prefix": PREFIX + "/", "status": "ENDED"}]


def test_broken_connection_is_discarded_and_retry_reconnects(session_row):
    row = session_row
    dispatch(row, "Stream Start")
    first = row.dispatcher._connection
    row.db.execute("SELECT pg_terminate_backend(%s)", (first.info.backend_pid,))
    with pytest.raises(psycopg.OperationalError):
        dispatch(row, "Recording End")
    assert row.dispatcher._connection is None
    dispatch(row, "Recording End")
    assert recordings(row) == [{"prefix": PREFIX + "/", "status": "ENDED"}]


@pytest.mark.parametrize("kind", ["unknown_type", "unknown_action", "wrong_source", "missing_channel"])
def test_ignored_event_needs_no_database(dispatcher, monkeypatch, caplog, kind):
    incoming = event("arn:aws:ivs:us-west-2:123456789012:channel/AbCdef1G2hij", "Stream Start")
    if kind == "unknown_type":
        incoming["detail-type"] = "IVS Stream Health Change"
    elif kind == "unknown_action":
        incoming["detail"]["event_name"] = "Session Created"
    elif kind == "wrong_source":
        incoming["source"] = "other.service"
    else:
        incoming["resources"] = []
    monkeypatch.setattr(dispatcher, "_get_connection", Mock(side_effect=AssertionError("DB used")))
    assert dispatcher.handler(incoming, None)["changed"] == []
    assert len(caplog.records) == 1
    assert json.loads(caplog.records[0].message)["session_id"] is None


def test_e1_test_event_records_ended_session(session_row):
    """E1 (SRS 8.1): buổi đã ENDED nhận một Recording End giả lập (source syncstream.test) thì chốt
    RECORDED như sự kiện IVS thật."""
    row = session_row
    teacher_ends(row)
    incoming = event(row.arn, "Recording End", prefix="test-recordings/e1/rec-01")
    incoming["source"] = "syncstream.test"
    row.dispatcher.handler(incoming, None)
    final = snapshot(row)
    assert (final["recording_status"], final["recording_prefix"]) == ("RECORDED", "test-recordings/e1/rec-01/")


def test_database_url_overrides_all_settings(dispatcher, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://local:pass@localhost/db?sslmode=disable")
    monkeypatch.setenv("DB_PORT", "not-an-integer")
    assert dispatcher._connection_settings() == {
        "conninfo": "postgresql://local:pass@localhost/db?sslmode=disable",
    }


@pytest.mark.parametrize("overrides", [False, True])
def test_secret_is_cached_and_never_logged(dispatcher, monkeypatch, caplog, overrides):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key in ("DB_PORT", "DB_SSLMODE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DB_HOST", "rds.internal")
    monkeypatch.setenv("DB_NAME", "syncstream")
    monkeypatch.setenv("DB_SECRET_ARN", "arn:aws:secretsmanager:us-west-2:123456789012:secret:test")
    if overrides:
        monkeypatch.setenv("DB_PORT", "5433")
        monkeypatch.setenv("DB_SSLMODE", "verify-full")
    client = Mock()
    client.get_secret_value.return_value = {
        "SecretString": json.dumps({"username": "db-user", "password": "p@ss with ' quotes"}),
    }
    factory = Mock(return_value=client)
    monkeypatch.setattr(dispatcher.boto3, "client", factory)
    settings = dispatcher._connection_settings()
    assert settings == {
        "host": "rds.internal", "dbname": "syncstream", "user": "db-user",
        "password": "p@ss with ' quotes", "port": 5433 if overrides else 5432,
        "sslmode": "verify-full" if overrides else "require",
    }
    assert dispatcher._connection_settings() is settings
    factory.assert_called_once()
    assert factory.call_args.args == ("secretsmanager",)
    client.get_secret_value.assert_called_once_with(SecretId=os.environ["DB_SECRET_ARN"])
    assert not caplog.records


def test_start_pipeline_input_and_processing(session_row, sfn):
    row = session_row
    first, second = PREFIX, PREFIX + "-second"
    dispatch(row, "Recording Start", prefix=first, time=at(0))
    dispatch(row, "Recording End", prefix=first, time=at(5))
    dispatch(row, "Recording Start", prefix=second, time=at(10))
    teacher_ends(row)
    assert sfn.calls == []  # Mảnh thứ hai còn mở.
    dispatch(row, "Recording End", prefix=second, time=at(20))
    stored = snapshot(row)
    assert stored["processing_status"] == "PROCESSING"
    assert stored["execution_arn"] == (
        "arn:aws:states:us-west-2:123456789012:execution:syncstream-test-pipeline:" + f"ss-{row.id}")
    assert stored["processing_started_at"] is not None
    payload = json.loads(sfn.calls[0]["input"])
    assert payload == {"session_id": str(row.id), "recording_prefix": first + "/",
                       "recording_prefixes": [first + "/", second + "/"], "language": "vi-VN"}
    # Hàm dùng chung với reconciler: gọi lại không khởi động thêm execution nào.
    assert row.dispatcher.start_pipeline(row.dispatcher._get_connection(), row.id) is None
    assert len(sfn.calls) == 1


def test_start_retried_after_step_functions_error(session_row, sfn):
    row = session_row
    dispatch(row, "Recording Start")
    teacher_ends(row)
    original = event(row.arn, "Recording End")
    sfn.fail_next = RuntimeError("ThrottlingException")
    with pytest.raises(RuntimeError):
        row.dispatcher.handler(original, None)
    stored = snapshot(row)
    # Trạng thái ghi hình đã commit; chỉ phần khởi động lỗi, EventBridge sẽ giao lại sự kiện.
    assert (stored["recording_status"], stored["processing_status"]) == ("RECORDED", "NOT_STARTED")
    row.dispatcher.handler(deepcopy(original), None)  # Lần giao lại.
    assert snapshot(row)["processing_status"] == "PROCESSING"
    assert len(sfn.executions) == 1
