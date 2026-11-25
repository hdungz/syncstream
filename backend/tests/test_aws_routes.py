import json
from datetime import UTC, datetime
from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.auth import DEMO_STUDENT, DEMO_TEACHER
from app.db.models import RecordingRow, SessionRow
from app.db.seed import DEMO_CLASS, DEMO_SCHEDULED
from app.db.session import get_engine
from app.main import app

pytestmark = pytest.mark.usefixtures("fresh_database", "fake_aws")
client = TestClient(app)
T = {"X-Debug-Role": "teacher"}
S = {"X-Debug-Role": "student"}


def create_session():
    return client.post(f"/api/classes/{DEMO_CLASS}/sessions", headers=T,
                       json={"title": "AWS session", "scheduled_at": "2026-11-20T09:00:00Z"})


def provision_seeded_session(**values):
    with Session(get_engine()) as db, db.begin():
        row = db.get_one(SessionRow, DEMO_SCHEDULED)
        row.channel_arn, row.chat_room_arn = "arn:local:channel", "arn:local:room"
        for name, value in values.items():
            setattr(row, name, value)


def test_create_stores_arns(fake_aws):
    response = create_session()
    assert response.status_code == 201
    session_id = UUID(response.json()["id"])
    with Session(get_engine()) as db:
        row = db.get_one(SessionRow, session_id)
        assert row.channel_arn == f"arn:channel:{session_id}"
        assert row.chat_room_arn == f"arn:room:{session_id}"
    assert fake_aws.calls == [("create_channel", session_id, DEMO_CLASS),
                              ("create_room", session_id, DEMO_CLASS)]


def test_room_failure_cleans_channel_and_row(fake_aws):
    fake_aws.fail_room = True
    response = create_session()
    assert response.status_code == 502
    assert "Không thể tạo" in response.json()["detail"]
    session_id = fake_aws.calls[0][1]
    assert fake_aws.calls[-1] == ("delete_channel", f"arn:channel:{session_id}")
    with Session(get_engine()) as db:
        assert db.get(SessionRow, session_id) is None
        assert db.scalar(select(func.count()).select_from(SessionRow)) == 3


def test_channel_failure_removes_row(fake_aws, monkeypatch):
    def fail(session_id, class_id):
        fake_aws.calls.append(("failed_channel", session_id))
        raise RuntimeError("channel failed")
    monkeypatch.setattr(fake_aws, "create_channel", fail)
    assert create_session().status_code == 502
    with Session(get_engine()) as db:
        assert db.get(SessionRow, fake_aws.calls[0][1]) is None


def test_commit_failure_deletes_room_and_channel(fake_aws, monkeypatch):
    def fail_commit(self):
        raise RuntimeError("commit failed")
    monkeypatch.setattr(Session, "commit", fail_commit)
    assert create_session().status_code == 502
    session_id = fake_aws.calls[0][1]
    assert fake_aws.calls[-2:] == [("delete_room", f"arn:room:{session_id}"),
                                  ("delete_channel", f"arn:channel:{session_id}")]
    with Session(get_engine()) as db:
        assert db.get(SessionRow, session_id) is None


def test_broadcast(fake_aws):
    provision_seeded_session()
    url = f"/api/sessions/{DEMO_SCHEDULED}/broadcast"
    assert client.get(url, headers=S).status_code == 403
    assert fake_aws.calls == []
    response = client.get(url, headers=T)
    assert response.status_code == 200
    assert response.json() == {"ingest_endpoint": "rtmps://ingest.example:443/app/",
                               "stream_key": "local-stream-key"}
    assert fake_aws.calls == [("get_channel", "arn:local:channel"), ("get_stream_key", "arn:local:channel")]


def test_broadcast_without_channel(fake_aws):
    assert client.get(f"/api/sessions/{DEMO_SCHEDULED}/broadcast", headers=T).status_code == 409
    assert fake_aws.calls == []


def test_live_playback_signed_with_p384(fake_aws):
    provision_seeded_session(session_status="LIVE")
    before = datetime.now(UTC).timestamp()
    response = client.get(f"/api/sessions/{DEMO_SCHEDULED}/playback", headers=S)
    after = datetime.now(UTC).timestamp()
    assert response.status_code == 200
    body = response.json()
    claims = jwt.decode(body["token"], fake_aws.private_key.public_key(), algorithms=["ES384"])
    assert claims["aws:channel-arn"] == "arn:local:channel"
    assert claims["aws:access-control-allow-origin"] == "*"
    assert before + 599 <= claims["exp"] <= after + 600
    assert datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00")).timestamp() == claims["exp"]
    assert body["mode"] == "live"
    assert body["url"] == f"https://playback.example/live.m3u8?token={body['token']}"
    assert ("sign_playback_token", "arn:local:channel", 600) in fake_aws.calls


def test_playback_not_live(fake_aws):
    assert client.get(f"/api/sessions/{DEMO_SCHEDULED}/playback", headers=S).status_code == 409
    assert fake_aws.calls == []


def test_replay_sets_channel_scoped_signed_cookies(fake_aws):
    account_id, channel_id = "123456789012", "channel-abc"
    prefix = f"ivs/v1/{account_id}/{channel_id}/2026/11/10/10/0/recording-1/"
    provision_seeded_session(
        recording_status="RECORDED",
        channel_arn=f"arn:aws:ivs:ap-south-1:{account_id}:channel/{channel_id}",
        recording_prefix=prefix,
    )
    response = client.get(f"/api/sessions/{DEMO_SCHEDULED}/playback", headers=S)
    assert response.status_code == 200
    assert response.json()["mode"] == "replay"
    assert response.json()["url"] == f"https://cdn.example.test/{prefix}media/hls/master.m3u8"
    assert response.json()["fragment_urls"] == [response.json()["url"]]
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 3
    for name in ("CloudFront-Policy", "CloudFront-Signature", "CloudFront-Key-Pair-Id"):
        cookie = next(value for value in cookies if value.startswith(name + "="))
        assert f"Path=/ivs/v1/{account_id}/{channel_id}/" in cookie
        assert "Max-Age=7200" in cookie
        assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert ("sign_cloudfront_cookies",
            f"https://cdn.example.test/ivs/v1/{account_id}/{channel_id}/*", 7200) in fake_aws.calls


def test_replay_lists_every_good_fragment_in_recording_order(fake_aws):
    account_id, channel_id = "123456789012", "channel-abc"
    base = f"ivs/v1/{account_id}/{channel_id}/2026/11/24/10/"
    first, second, third = (f"{base}{m}/rec-{n}/" for n, m in ((1, 0), (2, 5), (3, 9)))
    provision_seeded_session(
        recording_status="RECORDED",
        channel_arn=f"arn:aws:ivs:ap-south-1:{account_id}:channel/{channel_id}",
        recording_prefix=first,
    )
    with Session(get_engine()) as db, db.begin():
        db.add_all([
            RecordingRow(session_id=DEMO_SCHEDULED, prefix=third, status="ENDED",
                         started_at=datetime(2026, 11, 24, 10, 9, tzinfo=UTC)),
            RecordingRow(session_id=DEMO_SCHEDULED, prefix=f"{base}7/rec-failed/", status="FAILED",
                         started_at=datetime(2026, 11, 24, 10, 7, tzinfo=UTC)),
            RecordingRow(session_id=DEMO_SCHEDULED, prefix=first, status="ENDED",
                         started_at=datetime(2026, 11, 24, 10, 0, tzinfo=UTC)),
            RecordingRow(session_id=DEMO_SCHEDULED, prefix=second, status="ENDED",
                         started_at=datetime(2026, 11, 24, 10, 5, tzinfo=UTC)),
        ])
    response = client.get(f"/api/sessions/{DEMO_SCHEDULED}/playback", headers=S)
    assert response.status_code == 200
    body = response.json()
    assert body["fragment_urls"] == [f"https://cdn.example.test/{p}media/hls/master.m3u8"
                                     for p in (first, second, third)]
    assert body["url"] == body["fragment_urls"][0]


def test_replay_rejects_fragment_outside_channel(fake_aws):
    account_id, channel_id = "123456789012", "channel-abc"
    first = f"ivs/v1/{account_id}/{channel_id}/2026/11/24/10/0/rec-1/"
    provision_seeded_session(
        recording_status="RECORDED",
        channel_arn=f"arn:aws:ivs:ap-south-1:{account_id}:channel/{channel_id}",
        recording_prefix=first,
    )
    with Session(get_engine()) as db, db.begin():
        db.add(RecordingRow(session_id=DEMO_SCHEDULED, prefix=f"ivs/v1/{account_id}/other/rec-2/",
                            status="ENDED", started_at=datetime(2026, 11, 24, 10, 5, tzinfo=UTC)))
    response = client.get(f"/api/sessions/{DEMO_SCHEDULED}/playback", headers=S)
    assert response.status_code == 502
    assert fake_aws.calls == []


def test_replay_cookie_paths_do_not_collide_between_sessions(fake_aws):
    first = client.post(f"/api/classes/{DEMO_CLASS}/sessions", headers=T,
                        json={"title": "Replay one", "scheduled_at": "2026-11-20T09:00:00Z"})
    second = client.post(f"/api/classes/{DEMO_CLASS}/sessions", headers=T,
                         json={"title": "Replay two", "scheduled_at": "2026-11-20T10:00:00Z"})
    assert first.status_code == second.status_code == 201
    ids = [first.json()["id"], second.json()["id"]]
    channels = [("123456789012", "channel-one"), ("123456789012", "channel-two")]
    paths = []
    for session_id, (account_id, channel_id) in zip(ids, channels, strict=True):
        prefix = f"ivs/v1/{account_id}/{channel_id}/2026/11/10/10/0/{session_id}/"
        with Session(get_engine()) as db, db.begin():
            row = db.get_one(SessionRow, UUID(session_id))
            row.session_status = "ENDED"
            row.recording_status = "RECORDED"
            row.channel_arn = f"arn:aws:ivs:ap-south-1:{account_id}:channel/{channel_id}"
            row.recording_prefix = prefix
        response = client.get(f"/api/sessions/{session_id}/playback", headers=S)
        assert response.status_code == 200
        cookie = next(value for value in response.headers.get_list("set-cookie")
                      if value.startswith("CloudFront-Policy="))
        path = f"Path=/ivs/v1/{account_id}/{channel_id}/"
        assert path in cookie
        paths.append(path)
    assert paths[0] != paths[1]


def test_replay_rejects_recording_prefix_outside_channel(fake_aws):
    provision_seeded_session(
        recording_status="RECORDED",
        channel_arn="arn:aws:ivs:ap-south-1:123456789012:channel/channel-abc",
        recording_prefix="ivs/v1/123456789012/another-channel/recording/",
    )
    response = client.get(f"/api/sessions/{DEMO_SCHEDULED}/playback", headers=S)
    assert response.status_code == 502
    assert fake_aws.calls == []


@pytest.mark.parametrize(("headers", "user_id", "caps"), [
    (T, DEMO_TEACHER, ["SEND_MESSAGE", "DELETE_MESSAGE", "DISCONNECT_USER"]),
    (S, DEMO_STUDENT, ["SEND_MESSAGE"]),
    # Classroom enrollment, rather than the token's global group, determines moderation rights.
    ({"X-Debug-Role": "teacher", "X-Debug-User": DEMO_STUDENT}, DEMO_STUDENT, ["SEND_MESSAGE"]),
])
def test_chat_capabilities_and_display_name(fake_aws, headers, user_id, caps):
    provision_seeded_session()
    response = client.post(f"/api/sessions/{DEMO_SCHEDULED}/chat-token", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"token": "local-chat-token", "session_expires_at": "2030-01-01T00:00:00Z",
                               "capabilities": caps}
    assert fake_aws.calls == [("display_name", user_id),
                              ("create_chat_token", "arn:local:room", user_id, "Tên hiển thị", caps)]

def test_recorded_session_rejects_chat_token(fake_aws):
    provision_seeded_session(
        recording_status="RECORDED",
        chat_room_arn="arn:local:room",
    )

    response = client.post(
        f"/api/sessions/{DEMO_SCHEDULED}/chat-token",
        headers=T,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Buổi học đã kết thúc, phòng chat không còn hoạt động"
    assert fake_aws.calls == []

@pytest.mark.parametrize("suffix", ["broadcast", "playback", "chat-token"])
def test_outsiders_get_404_before_aws(fake_aws, suffix):
    url = f"/api/sessions/{DEMO_SCHEDULED}/{suffix}"
    call = client.post if suffix == "chat-token" else client.get
    assert call(url, headers={"X-Debug-User": "outsider"}).status_code == 404
    assert fake_aws.calls == []


def add_recording(prefix, status, minute):
    with Session(get_engine()) as db, db.begin():
        db.execute(text("""INSERT INTO session_recordings (session_id, prefix, status, started_at, ended_at)
                           VALUES (:id, :p, :s, :t, CASE WHEN :s = 'RECORDING' THEN NULL ELSE :t END)"""),
                   {"id": DEMO_SCHEDULED, "p": prefix, "s": status,
                    "t": datetime(2026, 11, 7, 12, minute, tzinfo=UTC)})


def stored():
    with Session(get_engine()) as db:
        return db.get_one(SessionRow, DEMO_SCHEDULED)


def test_end_session_requires_class_teacher(fake_aws):
    provision_seeded_session(session_status="LIVE")
    url = f"/api/sessions/{DEMO_SCHEDULED}/end"
    assert client.post(url, headers=S).status_code == 403
    assert client.post(url, headers={"X-Debug-Role": "teacher", "X-Debug-User": "outsider"}).status_code == 404
    assert stored().session_status == "LIVE"
    assert fake_aws.calls == []


def test_end_live_session_stops_stream_and_waits_for_open_recording(fake_aws):
    provision_seeded_session(session_status="LIVE", recording_status="RECORDING", stream_online=True)
    add_recording("ivs/a/", "RECORDING", 0)
    response = client.post(f"/api/sessions/{DEMO_SCHEDULED}/end", headers=T)
    assert response.status_code == 200
    body = response.json()
    assert (body["session_status"], body["recording_status"], body["stream_online"]) == ("ENDED", "RECORDING", False)
    assert fake_aws.calls == [("end_broadcast", "arn:local:channel")]
    # Mảnh còn mở: chờ Recording End từ dispatcher mới RECORDED.
    assert stored().recorded_at is None


def test_end_after_all_pieces_closed_finalizes_now(fake_aws):
    provision_seeded_session(session_status="LIVE", recording_status="RECORDING")
    add_recording("ivs/b/", "ENDED", 20)
    add_recording("ivs/a/", "ENDED", 5)
    body = client.post(f"/api/sessions/{DEMO_SCHEDULED}/end", headers=T).json()
    assert body["recording_status"] == "RECORDED"
    row = stored()
    assert row.recording_prefix == "ivs/a/"  # Mảnh bắt đầu sớm nhất.
    assert row.recorded_at == datetime(2026, 11, 7, 12, 20, tzinfo=UTC)
    # Không còn sự kiện IVS nào sẽ tới: API tự khởi động pipeline với đủ các mảnh theo thứ tự.
    start = [c for c in fake_aws.calls if c[0] == "start_pipeline"]
    assert len(start) == 1
    assert json.loads(start[0][2]) == {"session_id": str(DEMO_SCHEDULED), "recording_prefix": "ivs/a/",
                                       "recording_prefixes": ["ivs/a/", "ivs/b/"], "language": "vi-VN"}
    assert (row.processing_status, row.execution_arn) == (
        "PROCESSING", f"arn:aws:states:local:1:execution:pipeline:ss-{DEMO_SCHEDULED}")
    assert body["processing_status"] == "PROCESSING"


def test_end_survives_pipeline_start_failure(fake_aws):
    provision_seeded_session(session_status="LIVE", recording_status="RECORDING")
    add_recording("ivs/a/", "ENDED", 5)
    fake_aws.fail_pipeline = True
    response = client.post(f"/api/sessions/{DEMO_SCHEDULED}/end", headers=T)
    assert response.status_code == 200
    row = stored()
    # Buổi vẫn RECORDED; reconciler (trường hợp 3) sẽ khởi động sau.
    assert (row.recording_status, row.processing_status) == ("RECORDED", "NOT_STARTED")


def test_end_is_idempotent_and_blocks_broadcast(fake_aws):
    provision_seeded_session(session_status="LIVE")
    url = f"/api/sessions/{DEMO_SCHEDULED}/end"
    first = client.post(url, headers=T).json()
    ended_at = stored().ended_at
    assert client.post(url, headers=T).json()["session_status"] == first["session_status"] == "ENDED"
    assert stored().ended_at == ended_at
    assert client.get(f"/api/sessions/{DEMO_SCHEDULED}/broadcast", headers=T).status_code == 409


def test_end_survives_ivs_failure(fake_aws):
    provision_seeded_session(session_status="LIVE")
    fake_aws.fail_end = True
    response = client.post(f"/api/sessions/{DEMO_SCHEDULED}/end", headers=T)
    assert response.status_code == 200
    assert stored().session_status == "ENDED"


def test_status_exposes_live_at_and_signal(fake_aws):
    live_at = datetime(2026, 11, 7, 12, 47, tzinfo=UTC)
    provision_seeded_session(session_status="LIVE", live_at=live_at, stream_online=False)
    body = client.get(f"/api/sessions/{DEMO_SCHEDULED}/status", headers=S).json()
    assert datetime.fromisoformat(body["live_at"].replace("Z", "+00:00")) == live_at
    assert body["stream_online"] is False
