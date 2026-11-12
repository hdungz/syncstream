from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.usefixtures("fresh_database", "fake_aws")

client = TestClient(app)
T = {"X-Debug-Role": "teacher"}
S = {"X-Debug-Role": "student"}


def first_class(h):
    return client.get("/api/classes", headers=h).json()[0]


def session_by_title(class_id, part):
    rows = client.get(f"/api/classes/{class_id}/sessions", headers=S).json()
    return next(r for r in rows if part in r["title"])


def test_join_code_only_for_teacher():
    assert first_class(T)["join_code"]
    assert first_class(S)["join_code"] is None


def test_student_cannot_create_class_or_session():
    assert client.post("/api/classes", json={"name": "x"}, headers=S).status_code == 403
    cid = first_class(S)["id"]
    r = client.post(f"/api/classes/{cid}/sessions", json={"title": "x", "scheduled_at": "2026-11-20T09:00:00Z"}, headers=S)
    assert r.status_code == 403


def test_outsider_gets_404():
    outsider = {"X-Debug-Role": "student", "X-Debug-User": str(uuid4())}
    cid = first_class(S)["id"]
    assert client.get(f"/api/classes/{cid}/sessions", headers=outsider).status_code == 404


def test_teacher_creates_class_student_joins():
    c = client.post("/api/classes", json={"name": "Lớp mới"}, headers=T).json()
    other = {"X-Debug-Role": "student", "X-Debug-User": str(uuid4())}
    r = client.post("/api/classes/join", json={"join_code": c["join_code"].lower()}, headers=other)
    assert r.status_code == 200 and r.json()["my_role"] == "student"


def test_ready_session_has_summary_transcript_and_replay():
    cid = first_class(S)["id"]
    s = session_by_title(cid, "Auto Scaling")
    detail = client.get(f"/api/sessions/{s['id']}", headers=S).json()
    assert detail["summary"] and detail["chapters"][0]["start_s"] == 0.0
    assert client.get(f"/api/sessions/{s['id']}/transcript", headers=S).json()["chunks"]
    pb = client.get(f"/api/sessions/{s['id']}/playback", headers=S)
    assert pb.json()["mode"] == "replay" and "set-cookie" not in pb.headers


def test_processing_session_status_and_transcript_409():
    cid = first_class(S)["id"]
    s = session_by_title(cid, "CloudWatch")
    assert client.get(f"/api/sessions/{s['id']}/status", headers=S).json()["processing_status"] == "PROCESSING"
    assert client.get(f"/api/sessions/{s['id']}/transcript", headers=S).status_code == 409


def test_broadcast_teacher_only():
    cid = first_class(S)["id"]
    s = session_by_title(cid, "serverless")
    assert client.get(f"/api/sessions/{s['id']}/broadcast", headers=S).status_code == 403
    assert client.get(f"/api/sessions/{s['id']}/broadcast", headers=T).status_code == 409


def test_search_and_ask():
    cid = first_class(S)["id"]
    hits = client.get(f"/api/classes/{cid}/search", params={"q": "target tracking"}, headers=S).json()["hits"]
    assert hits and hits[0]["start_s"] == 120.0
    s = session_by_title(cid, "Auto Scaling")
    ok = client.post(f"/api/sessions/{s['id']}/ask", json={"question": "target tracking là gì"}, headers=S).json()
    assert ok["grounded"] and ok["citations"]
    no = client.post(f"/api/sessions/{s['id']}/ask", json={"question": "kubernetes helm chart"}, headers=S).json()
    assert no == {"grounded": False, "answer": None, "citations": []}


def test_search_vietnamese_with_and_without_diacritics():
    cid = first_class(S)["id"]

    without_diacritics = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "tu dong"},
        headers=S,
    )
    with_diacritics = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "tự động"},
        headers=S,
    )

    assert without_diacritics.status_code == 200
    assert with_diacritics.status_code == 200

    hits_without = without_diacritics.json()["hits"]
    hits_with = with_diacritics.json()["hits"]

    assert hits_without
    assert hits_with

    hit_without = hits_without[0]
    hit_with = hits_with[0]

    assert hit_without["session_id"] == hit_with["session_id"]
    assert hit_without["chunk_no"] == hit_with["chunk_no"]
    assert hit_without["start_s"] == hit_with["start_s"]

    assert hit_without["chunk_no"] == 0
    assert hit_without["start_s"] == 0.0
    assert "tự động" in hit_without["snippet"]


def test_search_scoped_to_class():
    c = client.post("/api/classes", json={"name": "Lớp riêng"}, headers=T).json()
    response = client.get(f"/api/classes/{c['id']}/search", params={"q": "target tracking"}, headers=T)
    assert response.json()["hits"] == []


def test_session_creation_persists_and_join_is_idempotent():
    teacher = {"X-Debug-Role": "teacher", "X-Debug-User": "teacher-sub"}
    student = {"X-Debug-Role": "student", "X-Debug-User": "student-sub"}
    c = client.post("/api/classes", json={"name": "Lớp bền vững"}, headers=teacher).json()
    for _ in range(2):
        joined = client.post("/api/classes/join", json={"join_code": c["join_code"]}, headers=student)
        assert joined.status_code == 200
    response = client.post(f"/api/classes/{c['id']}/sessions", headers=teacher,
                           json={"title": "Buổi mới", "scheduled_at": "2026-11-20T09:00:00Z"})
    assert response.status_code == 201
    detail = client.get(f"/api/sessions/{response.json()['id']}", headers=student)
    assert detail.status_code == 200 and detail.json()["title"] == "Buổi mới"
    assert detail.json()["status"]["session_status"] == "SCHEDULED"
    outsider = {"X-Debug-User": "outsider-sub"}
    assert client.get(f"/api/sessions/{response.json()['id']}", headers=outsider).status_code == 404
