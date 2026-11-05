from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
import os
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest

from conftest import load_dispatcher


PREFIX = "ivs/v1/123456789012/AbCdef1G2hij/2020/6/23/20/12/j8Z9O91ndcVs"


def event(arn, action, *, prefix=PREFIX):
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
        "time": "2020-06-24T07:51:32Z", "region": "us-west-2",
        "resources": [arn], "detail": detail,
    }


def snapshot(row):
    return row.db.execute("SELECT * FROM sessions WHERE id = %s", (row.id,)).fetchone()


def dispatch(row, action, **kwargs):
    return row.dispatcher.handler(event(row.arn, action, **kwargs), None)


def test_normal_flow(session_row, caplog):
    row = session_row
    assert dispatch(row, "Stream Start")["changed"] == ["session_status", "live_at", "updated_at"]
    live = snapshot(row)
    assert live["session_status"] == "LIVE"
    assert live["live_at"] == datetime(2020, 6, 24, 7, 51, 32, tzinfo=timezone.utc)
    dispatch(row, "Recording Start")
    recording = snapshot(row)
    assert recording["recording_status"] == "RECORDING"
    assert recording["recording_started_at"] == live["live_at"]
    dispatch(row, "Stream End")
    assert snapshot(row)["session_status"] == "ENDED"
    dispatch(row, "Recording End")
    recorded = snapshot(row)
    assert recorded["session_status"] == "ENDED"
    assert recorded["recording_status"] == "RECORDED"
    assert recorded["recording_prefix"] == PREFIX + "/"
    assert recorded["recorded_at"] == live["live_at"]
    assert recorded["ended_at"] == live["live_at"]
    assert recorded["processing_status"] == "NOT_STARTED"
    assert recorded["execution_arn"] is None
    assert recorded["extra_recording_count"] == 0
    assert len(caplog.records) == 4  # Exactly one structured line per event.
    logs = [json.loads(record.message) for record in caplog.records]
    assert logs[-1]["message"] == "would_start_execution"
    assert logs[-1]["execution_name"] == f"ss-{row.id}"
    assert all(log["session_id"] == str(row.id) for log in logs)


def test_duplicate_recording_end_is_noop(session_row, caplog):
    row = session_row
    original = event(row.arn, "Recording End")
    row.dispatcher.handler(original, None)
    before = snapshot(row)
    assert row.dispatcher.handler(deepcopy(original), None)["changed"] == []
    # Equivalent trailing slash and a new EventBridge ID still mean the same recording.
    assert dispatch(row, "Recording End", prefix=PREFIX + "/")["changed"] == []
    assert snapshot(row) == before
    assert sum("would_start_execution" in record.message for record in caplog.records) == 1


def test_late_starts_and_duplicate_end_do_not_regress(session_row):
    row = session_row
    dispatch(row, "Recording End")
    before = snapshot(row)
    for action in ("Stream Start", "Recording Start", "Stream End"):
        assert dispatch(row, action)["changed"] == []
    assert snapshot(row) == before
    assert before["live_at"] is None
    assert before["recording_started_at"] is None


@pytest.mark.parametrize("start_live", [False, True])
def test_recording_end_before_stream_end(session_row, start_live):
    row = session_row
    if start_live:
        dispatch(row, "Stream Start")
    dispatch(row, "Recording End")
    before = snapshot(row)
    assert before["session_status"] == "ENDED"
    assert before["recording_status"] == "RECORDED"
    assert dispatch(row, "Stream End")["changed"] == []
    assert snapshot(row) == before


def test_extra_recording_preserves_first_recording(session_row, caplog):
    row = session_row
    dispatch(row, "Recording End")
    before = snapshot(row)
    result = dispatch(row, "Recording End", prefix=PREFIX + "-second")
    after = snapshot(row)
    assert after["extra_recording_count"] == 1
    assert set(result["changed"]) == {"extra_recording_count", "updated_at"}
    for column in before.keys() - {"extra_recording_count", "updated_at"}:
        assert after[column] == before[column]
    assert after["updated_at"] > before["updated_at"]
    assert caplog.records[-1].levelno == logging.WARNING
    assert sum("would_start_execution" in record.message for record in caplog.records) == 1


@pytest.mark.parametrize("action", ["Recording Start Failure", "Recording End Failure"])
@pytest.mark.parametrize("start_recording", [False, True])
def test_failure_is_terminal(session_row, caplog, action, start_recording):
    row = session_row
    if start_recording:
        dispatch(row, "Recording Start")
    dispatch(row, action)
    failed = snapshot(row)
    assert failed["recording_status"] == "RECORDING_FAILED"
    assert caplog.records[-1].levelno == logging.ERROR
    assert json.loads(caplog.records[-1].message)["recording_status_reason"] == "ValidationException"
    for late_action in (action, "Recording Start", "Recording End"):
        assert dispatch(row, late_action)["changed"] == []
    after = snapshot(row)
    assert after["recording_status"] == "RECORDING_FAILED"
    assert after["recording_prefix"] is None
    assert after["recorded_at"] is None
    assert after == failed


def test_late_failure_cannot_replace_recorded(session_row, caplog):
    dispatch(session_row, "Recording End")
    before = snapshot(session_row)
    for action in ("Recording Start Failure", "Recording End Failure"):
        assert dispatch(session_row, action)["changed"] == []
        assert caplog.records[-1].levelno == logging.ERROR
    assert snapshot(session_row) == before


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


def test_transaction_rolls_back_both_statuses_on_failure(session_row, monkeypatch):
    row = session_row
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
    assert dispatch(row, "Recording End")["changed"]


def test_ten_concurrent_recording_ends_change_row_once(session_row):
    row = session_row
    incoming = event(row.arn, "Recording End")

    def invoke(_):
        # One connection/module per execution environment, as in real Lambda.
        instance = load_dispatcher()
        try:
            return instance.handler(deepcopy(incoming), None)
        finally:
            instance._discard_connection()

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(invoke, range(10)))
    assert sum(bool(result["changed"]) for result in results) == 1
    stored = snapshot(row)
    assert stored["recording_status"] == "RECORDED"
    assert stored["session_status"] == "ENDED"
    assert stored["extra_recording_count"] == 0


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
    assert snapshot(row)["recording_status"] == "RECORDED"


def test_broken_connection_is_discarded_and_retry_reconnects(session_row):
    row = session_row
    dispatch(row, "Stream Start")
    first = row.dispatcher._connection
    row.db.execute("SELECT pg_terminate_backend(%s)", (first.info.backend_pid,))
    with pytest.raises(psycopg.OperationalError):
        dispatch(row, "Recording End")
    assert row.dispatcher._connection is None
    dispatch(row, "Recording End")
    assert snapshot(row)["recording_status"] == "RECORDED"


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
