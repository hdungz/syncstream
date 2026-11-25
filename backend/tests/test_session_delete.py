"""S3.07: giáo viên sửa và xóa buổi học.

Buổi chưa từng ghi hình: xóa hẳn cùng kênh IVS và phòng chat. Buổi đã có bản ghi: chỉ ẩn (deleted_at), bản ghi gốc
giữ nguyên (FR-08). Đang phát hoặc đang lưu bản ghi: 409.
"""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import SessionRow
from app.db.seed import DEMO_CLASS, DEMO_READY, DEMO_SCHEDULED
from app.db.session import get_engine
from app.main import app

pytestmark = pytest.mark.usefixtures("fresh_database", "fake_aws")
client = TestClient(app)
T = {"X-Debug-Role": "teacher"}
S = {"X-Debug-Role": "student"}
OUTSIDER = {"X-Debug-Role": "teacher", "X-Debug-User": str(uuid4())}


def new_session(title="Buổi tạo nhầm"):
    r = client.post(f"/api/classes/{DEMO_CLASS}/sessions", headers=T,
                    json={"title": title, "scheduled_at": "2026-11-26T02:00:00Z"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def set_state(session_id, **values):
    with Session(get_engine()) as db, db.begin():
        row = db.get_one(SessionRow, UUID(str(session_id)))
        for name, value in values.items():
            setattr(row, name, value)


def row(session_id):
    with Session(get_engine()) as db:
        return db.get(SessionRow, UUID(str(session_id)))


def listed(headers=S):
    return [s["id"] for s in client.get(f"/api/classes/{DEMO_CLASS}/sessions", headers=headers).json()]


def test_scheduled_session_is_deleted_with_its_channel_and_room(fake_aws):
    sid = new_session()
    fake_aws.calls.clear()
    r = client.delete(f"/api/sessions/{sid}", headers=T)
    assert r.status_code == 204
    assert ("delete_room", f"arn:room:{sid}") in fake_aws.calls
    assert ("delete_channel", f"arn:channel:{sid}") in fake_aws.calls
    assert row(sid) is None
    assert sid not in listed()
    assert client.get(f"/api/sessions/{sid}", headers=T).status_code == 404


def test_recorded_session_is_only_hidden(fake_aws):
    r = client.delete(f"/api/sessions/{DEMO_READY}", headers=T)
    assert r.status_code == 204
    assert not [c for c in fake_aws.calls if c[0] in ("delete_channel", "delete_room")]
    hidden = row(DEMO_READY)
    assert hidden is not None and hidden.deleted_at is not None
    assert hidden.recording_prefix  # bản ghi vẫn trỏ tới S3, khôi phục được bằng cách xóa deleted_at
    assert str(DEMO_READY) not in listed(S) and str(DEMO_READY) not in listed(T)
    for path in ("", "/status", "/transcript", "/playback"):
        assert client.get(f"/api/sessions/{DEMO_READY}{path}", headers=S).status_code == 404
    # Xóa lần nữa: buổi đã ẩn coi như không còn.
    assert client.delete(f"/api/sessions/{DEMO_READY}", headers=T).status_code == 404


def test_hidden_session_leaves_search_and_ask(fake_aws):
    before = client.get(f"/api/classes/{DEMO_CLASS}/search", params={"q": "target tracking"}, headers=S).json()
    assert any(h["session_id"] == str(DEMO_READY) for h in before["hits"])
    assert client.delete(f"/api/sessions/{DEMO_READY}", headers=T).status_code == 204
    after = client.get(f"/api/classes/{DEMO_CLASS}/search", params={"q": "target tracking"}, headers=S).json()
    assert not any(h["session_id"] == str(DEMO_READY) for h in after["hits"])
    r = client.post(f"/api/sessions/{DEMO_READY}/ask", json={"question": "target tracking", "position_s": 0}, headers=S)
    assert r.status_code == 404


@pytest.mark.parametrize(("values", "message"), [
    ({"session_status": "LIVE"}, "đang phát"),
    ({"session_status": "ENDED", "recording_status": "RECORDING"}, "Đang lưu bản ghi"),
])
def test_live_or_recording_session_cannot_be_deleted(fake_aws, values, message):
    sid = new_session()
    set_state(sid, **values)
    r = client.delete(f"/api/sessions/{sid}", headers=T)
    assert r.status_code == 409 and message in r.json()["detail"]
    assert row(sid) is not None and row(sid).deleted_at is None


def test_only_the_class_teacher_can_delete_or_edit():
    sid = new_session()
    assert client.delete(f"/api/sessions/{sid}", headers=S).status_code == 403
    assert client.patch(f"/api/sessions/{sid}", json={"title": "x"}, headers=S).status_code == 403
    assert client.delete(f"/api/sessions/{sid}", headers=OUTSIDER).status_code == 404
    assert client.patch(f"/api/sessions/{sid}", json={"title": "x"}, headers=OUTSIDER).status_code == 404
    assert row(sid) is not None


def test_channel_delete_failure_keeps_the_session(fake_aws, monkeypatch):
    sid = new_session()

    def broken(arn):
        raise RuntimeError("ivs down")

    monkeypatch.setattr(fake_aws, "delete_channel", broken)
    assert client.delete(f"/api/sessions/{sid}", headers=T).status_code == 502
    assert row(sid) is not None


def test_session_module_item_goes_with_the_session(fake_aws):
    sid = new_session()
    module = client.post(f"/api/classes/{DEMO_CLASS}/modules", json={"title": "Tuần 1"}, headers=T).json()
    r = client.post(f"/api/modules/{module['id']}/items", headers=T,
                    json={"kind": "session", "title": "Buổi", "session_id": sid})
    assert r.status_code == 201, r.text
    assert client.delete(f"/api/sessions/{sid}", headers=T).status_code == 204
    modules = client.get(f"/api/classes/{DEMO_CLASS}/modules", headers=S).json()
    assert modules[0]["items"] == []


def test_hidden_session_items_disappear_and_cannot_be_linked(fake_aws):
    module = client.post(f"/api/classes/{DEMO_CLASS}/modules", json={"title": "Tuần 1"}, headers=T).json()
    item = {"kind": "session", "title": "Xem lại", "session_id": str(DEMO_READY)}
    assert client.post(f"/api/modules/{module['id']}/items", json=item, headers=T).status_code == 201
    assert client.delete(f"/api/sessions/{DEMO_READY}", headers=T).status_code == 204
    assert client.get(f"/api/classes/{DEMO_CLASS}/modules", headers=S).json()[0]["items"] == []
    assert client.post(f"/api/modules/{module['id']}/items", json=item, headers=T).status_code == 422


def test_teacher_edits_title_and_time():
    r = client.patch(f"/api/sessions/{DEMO_SCHEDULED}", headers=T,
                     json={"title": "  Tuần 11: Serverless (dời lịch)  ", "scheduled_at": "2026-12-01T03:00:00Z"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["title"] == "Tuần 11: Serverless (dời lịch)"
    assert body["scheduled_at"].startswith("2026-12-01T03:00:00")
    assert client.get(f"/api/sessions/{DEMO_SCHEDULED}", headers=S).json()["title"] == "Tuần 11: Serverless (dời lịch)"


@pytest.mark.parametrize("payload", [{}, {"title": "   "}, {"title": ""}])
def test_edit_rejects_empty_changes(payload):
    assert client.patch(f"/api/sessions/{DEMO_SCHEDULED}", json=payload, headers=T).status_code == 422
