from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app

client = TestClient(app)
T = {"X-Debug-Role": "teacher"}
S = {"X-Debug-Role": "student"}


@pytest.fixture(autouse=True)
def fresh_store():
    store.seed()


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
    assert pb.json()["mode"] == "replay" and "CloudFront-Policy" in pb.headers["set-cookie"]


def test_processing_session_status_and_transcript_409():
    cid = first_class(S)["id"]
    s = session_by_title(cid, "CloudWatch")
    assert client.get(f"/api/sessions/{s['id']}/status", headers=S).json()["processing_status"] == "PROCESSING"
    assert client.get(f"/api/sessions/{s['id']}/transcript", headers=S).status_code == 409


def test_broadcast_teacher_only():
    cid = first_class(S)["id"]
    s = session_by_title(cid, "serverless")
    assert client.get(f"/api/sessions/{s['id']}/broadcast", headers=S).status_code == 403
    assert client.get(f"/api/sessions/{s['id']}/broadcast", headers=T).status_code == 200


def test_search_and_ask():
    cid = first_class(S)["id"]
    hits = client.get(f"/api/classes/{cid}/search", params={"q": "target tracking"}, headers=S).json()["hits"]
    assert hits and hits[0]["start_s"] == 120.0
    s = session_by_title(cid, "Auto Scaling")
    ok = client.post(f"/api/sessions/{s['id']}/ask", json={"question": "target tracking là gì"}, headers=S).json()
    assert ok["grounded"] and ok["citations"]
    no = client.post(f"/api/sessions/{s['id']}/ask", json={"question": "kubernetes helm chart"}, headers=S).json()
    assert no == {"grounded": False, "answer": None, "citations": []}
