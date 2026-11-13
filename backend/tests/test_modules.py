"""S3: Modules kiểu Canvas, tài liệu và bài tập."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.usefixtures("fresh_database", "fake_aws")

client = TestClient(app)
T = {"X-Debug-Role": "teacher"}
S = {"X-Debug-Role": "student"}
S2 = {"X-Debug-Role": "student", "X-Debug-User": "student-2"}
OUTSIDER = {"X-Debug-Role": "student", "X-Debug-User": str(uuid4())}


def class_id():
    return client.get("/api/classes", headers=T).json()[0]["id"]


def join_second_student(cid):
    code = client.get("/api/classes", headers=T).json()[0]["join_code"]
    assert client.post("/api/classes/join", json={"join_code": code}, headers=S2).status_code == 200


def make_module(cid, title="Tuần 1"):
    r = client.post(f"/api/classes/{cid}/modules", json={"title": title}, headers=T)
    assert r.status_code == 201, r.text
    return r.json()


def upload(fake_aws, cid, name="de-bai.pdf", size=1000, headers=T, purpose="material", item_id=None):
    body = {"file_name": name, "content_type": "application/pdf", "size": size, "purpose": purpose}
    if item_id:
        body["item_id"] = item_id
    r = client.post(f"/api/classes/{cid}/uploads", json=body, headers=headers)
    assert r.status_code == 200, r.text
    key = r.json()["key"]
    fake_aws.objects[key] = size  # trình duyệt đã PUT xong
    return key


def test_student_sees_modules_but_cannot_edit():
    cid = class_id()
    module = make_module(cid)
    assert [m["title"] for m in client.get(f"/api/classes/{cid}/modules", headers=S).json()] == ["Tuần 1"]
    assert client.post(f"/api/classes/{cid}/modules", json={"title": "x"}, headers=S).status_code == 403
    assert client.patch(f"/api/modules/{module['id']}", json={"title": "x"}, headers=S).status_code == 403
    assert client.post(f"/api/modules/{module['id']}/items",
                       json={"kind": "text", "title": "x", "body": "y"}, headers=S).status_code == 403
    assert client.get(f"/api/classes/{cid}/modules", headers=OUTSIDER).status_code == 404
    assert client.patch(f"/api/modules/{module['id']}", json={"title": "x"}, headers=OUTSIDER).status_code == 404


def test_items_of_each_kind_and_reordering(fake_aws):
    cid = class_id()
    first, second = make_module(cid, "Thông tin chung"), make_module(cid, "Tuần 1")
    session = client.get(f"/api/classes/{cid}/sessions", headers=T).json()[0]
    key = upload(fake_aws, cid)
    payloads = [
        {"kind": "text", "title": "Nội quy", "body": "Nộp bài đúng hạn."},
        {"kind": "link", "title": "Giáo trình", "url": "https://example.edu/book"},
        {"kind": "file", "title": "Slide", "file": {"key": key, "name": "Slide tuần 1.pdf"}},
        {"kind": "session", "title": "Xem lại buổi 1", "session_id": session["id"]},
    ]
    ids = []
    for payload in payloads:
        r = client.post(f"/api/modules/{first['id']}/items", json=payload, headers=T)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    items = client.get(f"/api/classes/{cid}/modules", headers=S).json()[0]["items"]
    assert [i["kind"] for i in items] == ["text", "link", "file", "session"]
    assert items[2]["file_size"] == 1000 and items[3]["session_title"] == session["title"]

    # Đưa file lên đầu, chuyển link sang mục khác, đưa mục "Tuần 1" lên trước.
    modules = client.patch(f"/api/module-items/{ids[2]}", json={"position": 0}, headers=T).json()
    assert [i["title"] for i in modules[0]["items"]] == ["Slide", "Nội quy", "Giáo trình", "Xem lại buổi 1"]
    modules = client.patch(f"/api/module-items/{ids[1]}", json={"module_id": second["id"]}, headers=T).json()
    assert [i["position"] for i in modules[0]["items"]] == [0, 1, 2]
    assert [i["title"] for i in modules[1]["items"]] == ["Giáo trình"]
    modules = client.patch(f"/api/modules/{second['id']}", json={"position": 0}, headers=T).json()
    assert [m["title"] for m in modules] == ["Tuần 1", "Thông tin chung"]

    url = client.get(f"/api/module-items/{ids[2]}/file", headers=S).json()["url"]
    assert url.endswith("?get") and ("presign_download", key, "Slide tuần 1.pdf", True) in fake_aws.calls

    assert client.delete(f"/api/modules/{first['id']}", headers=T).status_code == 204
    assert ("delete_material", key) in fake_aws.calls
    assert [m["title"] for m in client.get(f"/api/classes/{cid}/modules", headers=T).json()] == ["Tuần 1"]


def test_items_are_validated():
    cid = class_id()
    module = make_module(cid)
    other = client.post("/api/classes", json={"name": "Lớp khác"}, headers=T).json()
    other_session = client.post(f"/api/classes/{other['id']}/sessions",
                                json={"title": "x", "scheduled_at": "2026-12-01T09:00:00Z"}, headers=T).json()
    bad = [
        {"kind": "text", "title": "x", "body": "   "},
        {"kind": "link", "title": "x"},
        {"kind": "link", "title": "x", "url": "javascript:alert(1)"},
        {"kind": "file", "title": "x"},
        {"kind": "file", "title": "x", "file": {"key": f"materials/{other['id']}/a/b.pdf", "name": "b.pdf"}},
        {"kind": "file", "title": "x", "file": {"key": f"materials/{cid}/chua-tai/b.pdf", "name": "b.pdf"}},
        {"kind": "session", "title": "x", "session_id": other_session["id"]},
    ]
    for payload in bad:
        r = client.post(f"/api/modules/{module['id']}/items", json=payload, headers=T)
        assert r.status_code == 422, payload


def test_upload_rules(fake_aws):
    cid = class_id()
    body = {"file_name": "virus.exe", "content_type": "application/octet-stream", "size": 10, "purpose": "material"}
    assert client.post(f"/api/classes/{cid}/uploads", json=body, headers=T).status_code == 422
    body.update(file_name="big.pdf", content_type="application/pdf", size=50 * 1024 * 1024 + 1)
    assert client.post(f"/api/classes/{cid}/uploads", json=body, headers=T).status_code == 422
    body.update(size=10)
    assert client.post(f"/api/classes/{cid}/uploads", json=body, headers=S).status_code == 403
    r = client.post(f"/api/classes/{cid}/uploads", json={**body, "file_name": "Bài giảng đầu.pdf"}, headers=T)
    key = r.json()["key"]
    assert key.startswith(f"materials/{cid}/") and key.endswith("/Bai-giang-dau.pdf")
    assert r.json()["headers"] == {"Content-Type": "application/pdf"}
    assert ("presign_upload", key, "application/pdf", 10) in fake_aws.calls


def test_assignment_submit_resubmit_grade(fake_aws):
    cid = class_id()
    join_second_student(cid)
    module = make_module(cid)
    item = client.post(f"/api/modules/{module['id']}/items", json={
        "kind": "assignment", "title": "Bài tập 1", "body": "Tính E tại M.", "points": 10,
        "due_at": "2020-01-01T00:00:00Z",
    }, headers=T).json()

    # Học sinh 1 nộp file; key phải nằm trong thư mục của chính học sinh đó.
    key = upload(fake_aws, cid, "bai-lam.pdf", purpose="submission", item_id=item["id"], headers=S)
    stolen = {"file": {"key": key, "name": "x.pdf"}}
    assert client.put(f"/api/module-items/{item['id']}/submission", json=stolen, headers=S2).status_code == 422
    sub = client.put(f"/api/module-items/{item['id']}/submission",
                     json={"text": "Em làm như sau", "file": {"key": key, "name": "bài làm.pdf"}}, headers=S).json()
    assert sub["late"] and sub["student_name"] == "Tên hiển thị" and sub["file_size"] == 1000
    assert client.put(f"/api/module-items/{item['id']}/submission", json={"text": "Bài của em"},
                      headers=S2).status_code == 200
    assert client.put(f"/api/module-items/{item['id']}/submission", json={"text": "x"},
                      headers=T).status_code == 403

    assert client.get(f"/api/module-items/{item['id']}/submissions", headers=S).status_code == 403
    subs = client.get(f"/api/module-items/{item['id']}/submissions", headers=T).json()
    assert len(subs) == 2
    teacher_view = client.get(f"/api/classes/{cid}/modules", headers=T).json()[0]["items"][0]
    assert teacher_view["submission_count"] == 2 and teacher_view["my_submission"] is None

    assert client.patch(f"/api/submissions/{sub['id']}", json={"grade": 11}, headers=T).status_code == 422
    assert client.patch(f"/api/submissions/{sub['id']}", json={"grade": 9}, headers=S).status_code == 403
    graded = client.patch(f"/api/submissions/{sub['id']}", json={"grade": 9, "feedback": "Tốt"}, headers=T).json()
    assert graded["grade"] == 9 and graded["graded_at"]
    mine = client.get(f"/api/classes/{cid}/modules", headers=S).json()[0]["items"][0]["my_submission"]
    assert mine["grade"] == 9 and mine["feedback"] == "Tốt"

    # Học sinh 2 không tải được file của học sinh 1; giáo viên và chính chủ thì được.
    assert client.get(f"/api/submissions/{sub['id']}/file", headers=S2).status_code == 404
    assert client.get(f"/api/submissions/{sub['id']}/file", headers=T).status_code == 200
    assert client.get(f"/api/submissions/{sub['id']}/file", headers=S).status_code == 200

    # Nộp lại: xóa điểm cũ, xóa file cũ.
    again = client.put(f"/api/module-items/{item['id']}/submission", json={"text": "Bản sửa"}, headers=S).json()
    assert again["grade"] is None and again["file_name"] is None
    assert ("delete_material", key) in fake_aws.calls


def test_upload_for_submission_requires_assignment(fake_aws):
    cid = class_id()
    module = make_module(cid)
    text_item = client.post(f"/api/modules/{module['id']}/items",
                            json={"kind": "text", "title": "x", "body": "y"}, headers=T).json()
    body = {"file_name": "a.pdf", "content_type": "application/pdf", "size": 10, "purpose": "submission"}
    assert client.post(f"/api/classes/{cid}/uploads", json=body, headers=S).status_code == 422
    body["item_id"] = text_item["id"]
    assert client.post(f"/api/classes/{cid}/uploads", json=body, headers=S).status_code == 409
