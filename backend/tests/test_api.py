import json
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
    assert pb.status_code == 200
    assert pb.json()["mode"] == "replay"
    assert "set-cookie" in pb.headers
    cookies = pb.headers.get_list("set-cookie")
    assert len(cookies) == 3
    assert any("CloudFront-Policy=" in cookie for cookie in cookies)
    assert any("CloudFront-Signature=" in cookie for cookie in cookies)
    assert any("CloudFront-Key-Pair-Id=" in cookie for cookie in cookies)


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


def test_search_and_ask(fake_aws):
    cid = first_class(S)["id"]
    hits = client.get(f"/api/classes/{cid}/search", params={"q": "target tracking"}, headers=S).json()["hits"]
    assert hits and hits[0]["start_s"] == 120.0
    s = session_by_title(cid, "Auto Scaling")
    fake_aws.llm.answer = json.dumps({"answer": "Target tracking giữ CPU quanh mức đặt.",
                                      "cited_chunks": [hits[0]["chunk_no"]]})
    ok = client.post(f"/api/sessions/{s['id']}/ask", json={"question": "target tracking là gì"}, headers=S).json()
    assert ok["grounded"] and ok["citations"] == [{"chunk_no": hits[0]["chunk_no"], "start_s": 120.0}]
    fake_aws.llm.prompts.clear()
    no = client.post(f"/api/sessions/{s['id']}/ask", json={"question": "kubernetes helm chart"}, headers=S).json()
    assert no == {"grounded": False, "answer": None, "citations": []}
    assert fake_aws.llm.prompts == []  # SRS 5.4: không có đoạn phù hợp thì không gọi LLM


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
    assert "<b>tự</b> <b>động</b>" in hit_without["snippet"]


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

# S2.08 - bổ sung kiểm thử status, transcript và class search.


def test_ready_status_returns_all_expected_states():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    response = client.get(f"/api/sessions/{session['id']}/status", headers=S)

    assert response.status_code == 200
    body = response.json()
    assert body["session_status"] == "ENDED"
    assert body["recording_status"] == "RECORDED"
    assert body["processing_status"] == "READY"
    assert body["updated_at"]


def test_processing_status_keeps_processing_state():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "CloudWatch")
    response = client.get(f"/api/sessions/{session['id']}/status", headers=S)

    assert response.status_code == 200
    assert response.json()["processing_status"] == "PROCESSING"


def test_status_rejects_unknown_session():
    response = client.get(f"/api/sessions/{uuid4()}/status", headers=S)
    assert response.status_code == 404


def test_status_is_not_visible_to_non_member():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    outsider = {"X-Debug-Role": "student", "X-Debug-User": str(uuid4())}

    response = client.get(f"/api/sessions/{session['id']}/status", headers=outsider)
    assert response.status_code == 404


def test_ready_transcript_returns_chunks_list():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    response = client.get(f"/api/sessions/{session['id']}/transcript", headers=S)

    assert response.status_code == 200
    assert isinstance(response.json()["chunks"], list)
    assert response.json()["chunks"]


def test_transcript_is_unavailable_while_processing():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "CloudWatch")
    response = client.get(f"/api/sessions/{session['id']}/transcript", headers=S)

    assert response.status_code == 409


def test_transcript_rejects_unknown_session():
    response = client.get(f"/api/sessions/{uuid4()}/transcript", headers=S)
    assert response.status_code == 404


def test_transcript_is_not_visible_to_non_member():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    outsider = {"X-Debug-Role": "student", "X-Debug-User": str(uuid4())}

    response = client.get(f"/api/sessions/{session['id']}/transcript", headers=outsider)
    assert response.status_code == 404


def test_transcript_chunks_contain_text_and_timing():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    chunks = client.get(
        f"/api/sessions/{session['id']}/transcript", headers=S
    ).json()["chunks"]

    assert all(chunk["text"].strip() for chunk in chunks)
    assert all(chunk["start_s"] >= 0 for chunk in chunks)
    assert all(chunk["no"] >= 0 for chunk in chunks)


def test_transcript_chunk_numbers_are_unique():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    chunks = client.get(
        f"/api/sessions/{session['id']}/transcript", headers=S
    ).json()["chunks"]

    numbers = [chunk["no"] for chunk in chunks]
    assert len(numbers) == len(set(numbers))


def test_transcript_chunk_numbers_are_contiguous():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    chunks = client.get(
        f"/api/sessions/{session['id']}/transcript", headers=S
    ).json()["chunks"]

    numbers = [chunk["no"] for chunk in chunks]
    assert numbers == list(range(len(numbers)))


def test_transcript_start_times_are_chronological():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    chunks = client.get(
        f"/api/sessions/{session['id']}/transcript", headers=S
    ).json()["chunks"]

    starts = [chunk["start_s"] for chunk in chunks]
    assert starts == sorted(starts)


def test_transcript_first_chunk_starts_at_zero():
    cid = first_class(S)["id"]
    session = session_by_title(cid, "Auto Scaling")
    chunks = client.get(
        f"/api/sessions/{session['id']}/transcript", headers=S
    ).json()["chunks"]

    assert chunks[0]["start_s"] == 0.0


def test_search_returns_expected_response_envelope():
    cid = first_class(S)["id"]
    response = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "target tracking"},
        headers=S,
    )

    assert response.status_code == 200
    assert isinstance(response.json()["hits"], list)


def test_search_target_tracking_finds_expected_chunk():
    cid = first_class(S)["id"]
    response = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "target tracking"},
        headers=S,
    )

    assert response.status_code == 200
    hits = response.json()["hits"]
    assert hits
    assert hits[0]["start_s"] == 120.0


def test_search_result_contains_snippet():
    cid = first_class(S)["id"]
    response = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "target tracking"},
        headers=S,
    )

    hit = response.json()["hits"][0]
    assert isinstance(hit["snippet"], str)
    assert hit["snippet"].strip()


def test_search_with_unmatched_keyword_returns_empty_list():
    cid = first_class(S)["id"]
    response = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "zzqvxx_not_found"},
        headers=S,
    )

    assert response.status_code == 200
    assert response.json()["hits"] == []


def test_search_is_limited_to_twenty_results():
    cid = first_class(S)["id"]
    response = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "the"},
        headers=S,
    )

    assert response.status_code == 200
    assert len(response.json()["hits"]) <= 20


def test_search_rejects_unknown_class():
    response = client.get(
        f"/api/classes/{uuid4()}/search",
        params={"q": "target tracking"},
        headers=S,
    )
    assert response.status_code == 404


def test_search_is_not_available_to_non_member():
    cid = first_class(S)["id"]
    outsider = {"X-Debug-Role": "student", "X-Debug-User": str(uuid4())}

    response = client.get(
        f"/api/classes/{cid}/search",
        params={"q": "target tracking"},
        headers=outsider,
    )
    assert response.status_code == 404



def test_search_ranks_exact_phrase_first_and_highlights_accented_words():
    """Đoạn chứa nguyên cụm "cường độ điện trường" phải đứng trước đoạn chỉ có các từ rải rác (kể cả khi các từ đó
    lặp nhiều lần), và đoạn trích phải tô đúng từ có dấu chứ không trả về đầu đoạn."""
    from sqlalchemy import text

    from app.db.session import get_engine

    cid = first_class(S)["id"]
    sid = session_by_title(cid, "Auto Scaling")["id"]
    scattered = (
        "Mở đầu buổi học rất dài để đoạn trích không bắt đầu ở chỗ có từ khóa. Đó là trường hợp điện thoại, "
        "đó là cường quốc, trường học, điện năng, độ dài, đó đó đó, trường trường, điện điện."
    )
    exact = (
        "Phần đầu này nói về bài tập tuần trước và cách nộp bài cho đúng hạn. "
        "Bây giờ ta tính cường độ điện trường tại điểm M cách điện tích một khoảng r."
    )
    with get_engine().begin() as connection:
        connection.execute(
            text("INSERT INTO transcript_chunks (session_id, no, start_s, end_s, text) VALUES "
                 "(:sid, 900, 900, 930, :a), (:sid, 901, 1200, 1230, :b)"),
            {"sid": sid, "a": scattered, "b": exact},
        )

    for q in ("cường độ điện trường", "cuong do dien truong"):
        hits = client.get(f"/api/classes/{cid}/search", params={"q": q}, headers=S).json()["hits"]
        assert hits[0]["chunk_no"] == 901, q
        assert "<b>cường</b> <b>độ</b> <b>điện</b> <b>trường</b>" in hits[0]["snippet"], q


# FR-13 có LLM: full-text lọc ứng viên, LLM chọn khoảng thời gian, API kiểm tra nguồn.

def _seed_field_chunks():
    from sqlalchemy import text

    from app.db.session import get_engine

    cid = first_class(S)["id"]
    sid = session_by_title(cid, "Auto Scaling")["id"]
    rows = [
        (900, 900.0, "Hôm nay mình nhắc lại bài tập về nhà tuần trước."),
        (901, 930.0, "Bây giờ ta tính cường độ điện trường tại điểm M cách điện tích q một khoảng r."),
        (902, 960.0, "Công thức là E bằng k nhân trị tuyệt đối q chia cho epsilon r bình."),
        (903, 990.0, "Xong phần này ta nghỉ giải lao năm phút."),
    ]
    with get_engine().begin() as connection:
        for no, start, body in rows:
            connection.execute(
                text("INSERT INTO transcript_chunks (session_id, no, start_s, end_s, text) "
                     "VALUES (:sid, :no, :start, :end, :body)"),
                {"sid": sid, "no": no, "start": start, "end": start + 30, "body": body},
            )
    return cid, sid


def test_search_moments_use_llm_choice_with_times_from_database(fake_aws):
    cid, sid = _seed_field_chunks()
    # Mã buổi trong prompt đánh theo thứ tự xuất hiện; chỉ có một buổi khớp nên là B1.
    fake_aws.llm.answer = ('Đây: {"moments": [{"session": "B1", "from": 901, "to": 902, '
                           '"title": "Công thức cường độ điện trường", '
                           '"explanation": "Thầy đưa công thức E = k|q|/(εr²) cho điện tích điểm."}]}')
    body = client.get(f"/api/classes/{cid}/search", params={"q": "cường độ điện trường"}, headers=S).json()
    assert body["ai_status"] == "ok"
    assert body["hits"][0]["chunk_no"] == 901
    [moment] = body["moments"]
    assert moment["session_id"] == sid
    assert (moment["start_s"], moment["end_s"]) == (930.0, 990.0)
    assert moment["chunk_nos"] == [901, 902]
    assert moment["title"] == "Công thức cường độ điện trường"
    # Ứng viên có cả đoạn ngữ cảnh liền kề (900, 902) dù đoạn đó không chứa đủ từ khóa.
    prompt = fake_aws.llm.prompts[0]
    assert "[B1#900 15:00]" in prompt and "[B1#902 16:00]" in prompt


def test_search_moments_drop_invented_sessions_and_chunks(fake_aws):
    cid, _ = _seed_field_chunks()
    fake_aws.llm.answer = json_moments([
        {"session": "B9", "from": 1, "to": 2, "title": "x", "explanation": "buổi không có"},
        {"session": "B1", "from": 901, "to": 950, "title": "x", "explanation": "đoạn không gửi đi"},
        {"session": "B1", "from": 902, "to": 901, "title": "x", "explanation": "ngược"},
        {"session": "B1", "from": 901, "to": 901, "title": "", "explanation": ""},
    ])
    body = client.get(f"/api/classes/{cid}/search", params={"q": "cường độ điện trường"}, headers=S).json()
    assert body["ai_status"] == "not_found" and body["moments"] == []
    assert body["hits"]


def test_search_falls_back_to_hits_when_llm_fails(fake_aws):
    cid, _ = _seed_field_chunks()
    fake_aws.llm.error = TimeoutError("bedrock chậm")
    body = client.get(f"/api/classes/{cid}/search", params={"q": "cường độ điện trường"}, headers=S).json()
    assert body["ai_status"] == "unavailable" and body["moments"] == []
    assert body["hits"][0]["chunk_no"] == 901


def test_search_retries_once_and_sends_schema(fake_aws):
    from app.search_ai import MOMENTS_SCHEMA

    cid, _ = _seed_field_chunks()
    fake_aws.llm.answers = ["xin lỗi, không có JSON",
                            json_moments([{"session": "B1", "from": 901, "to": 901, "title": "t", "explanation": "e"}])]
    body = client.get(f"/api/classes/{cid}/search", params={"q": "cường độ điện trường"}, headers=S).json()
    assert body["ai_status"] == "ok" and len(body["moments"]) == 1
    assert fake_aws.llm.schemas == [MOMENTS_SCHEMA, MOMENTS_SCHEMA]


def test_search_llm_result_is_cached(fake_aws):
    cid, _ = _seed_field_chunks()
    fake_aws.llm.answer = json_moments([{"session": "B1", "from": 901, "to": 901, "title": "t", "explanation": "e"}])
    for _ in range(2):
        body = client.get(f"/api/classes/{cid}/search", params={"q": "Cường độ  điện trường"}, headers=S).json()
        assert len(body["moments"]) == 1
    assert len(fake_aws.llm.prompts) == 1


def test_search_without_candidates_does_not_call_llm(fake_aws):
    cid = first_class(S)["id"]
    body = client.get(f"/api/classes/{cid}/search", params={"q": "zzzkhongcotu"}, headers=S).json()
    assert body == {"q": "zzzkhongcotu", "hits": [], "moments": [], "ai_status": "not_found"}
    assert fake_aws.llm.prompts == []


def json_moments(items):
    import json

    return json.dumps({"moments": items}, ensure_ascii=False)


# FR-15 có vị trí đang xem.

def _ready_session():
    cid = first_class(S)["id"]
    s = session_by_title(cid, "Auto Scaling")
    chunks = client.get(f"/api/sessions/{s['id']}/transcript", headers=S).json()["chunks"]
    return s["id"], chunks


def test_ask_about_current_position_sends_watching_chunks(fake_aws):
    sid, chunks = _ready_session()
    current = chunks[-1]
    fake_aws.llm.answer = json.dumps({"answer": "Đoạn này nói về giới hạn số máy.", "cited_chunks": [current["no"]]})
    body = client.post(f"/api/sessions/{sid}/ask",
                       json={"question": "đoạn này đang nói gì vậy", "position_s": current["start_s"] + 5},
                       headers=S).json()
    assert body["grounded"] and body["citations"] == [{"chunk_no": current["no"], "start_s": current["start_s"]}]
    prompt = fake_aws.llm.prompts[0]
    assert "## Đang xem" in prompt and f"[{current['no']} " in prompt
    assert "## Tóm tắt" in prompt


def test_ask_rejects_answer_without_valid_citation(fake_aws):
    sid, chunks = _ready_session()
    fake_aws.llm.answer = json.dumps({"answer": "Bịa ra.", "cited_chunks": [9999]})
    body = client.post(f"/api/sessions/{sid}/ask",
                       json={"question": "đoạn này nói gì", "position_s": chunks[0]["start_s"]}, headers=S).json()
    assert body == {"grounded": False, "answer": None, "citations": []}


def test_ask_follow_up_uses_history(fake_aws):
    sid, chunks = _ready_session()
    fake_aws.llm.answer = json.dumps({"answer": None, "cited_chunks": []})
    client.post(f"/api/sessions/{sid}/ask", json={
        "question": "cho ví dụ đi", "position_s": 0,
        "history": [{"question": "target tracking là gì", "answer": "Giữ CPU quanh mức đặt."}],
    }, headers=S)
    prompt = fake_aws.llm.prompts[0]
    assert "Học sinh: target tracking là gì" in prompt
    assert "## Đoạn liên quan tới câu hỏi" in prompt  # tìm thêm bằng câu hỏi trước


def test_ask_returns_503_when_llm_fails(fake_aws):
    sid, chunks = _ready_session()
    fake_aws.llm.error = TimeoutError("chậm")
    r = client.post(f"/api/sessions/{sid}/ask", json={"question": "đoạn này nói gì", "position_s": 0}, headers=S)
    assert r.status_code == 503


def test_ask_sends_answer_schema_to_llm(fake_aws):
    from app.ask_ai import ANSWER_SCHEMA

    sid, _ = _ready_session()
    fake_aws.llm.answer = json.dumps({"answer": None, "cited_chunks": []})
    client.post(f"/api/sessions/{sid}/ask", json={"question": "đoạn này nói gì", "position_s": 0}, headers=S)
    assert fake_aws.llm.schemas == [ANSWER_SCHEMA]


def test_ask_retries_once_when_llm_output_is_unusable(fake_aws):
    sid, chunks = _ready_session()
    fake_aws.llm.answers = ['{"answer": "bị cắt giữa chừng',
                            json.dumps({"answer": "Đoạn đầu giới thiệu bài.", "cited_chunks": [chunks[0]["no"]]})]
    r = client.post(f"/api/sessions/{sid}/ask", json={"question": "đoạn này nói gì", "position_s": 0}, headers=S)
    assert r.status_code == 200 and r.json()["grounded"]
    assert len(fake_aws.llm.prompts) == 2


def test_ask_gives_up_after_second_unusable_output(fake_aws):
    sid, _ = _ready_session()
    fake_aws.llm.answers = ["không có JSON", "vẫn không có JSON"]
    r = client.post(f"/api/sessions/{sid}/ask", json={"question": "đoạn này nói gì", "position_s": 0}, headers=S)
    assert r.status_code == 503
    assert "chưa trả lời được" in r.json()["detail"]
    assert len(fake_aws.llm.prompts) == 2


def test_ask_does_not_retry_timeouts(fake_aws):
    sid, _ = _ready_session()
    fake_aws.llm.error = TimeoutError("chậm")
    r = client.post(f"/api/sessions/{sid}/ask", json={"question": "đoạn này nói gì", "position_s": 0}, headers=S)
    assert r.status_code == 503 and len(fake_aws.llm.prompts) == 1


def test_ask_sends_current_frame_to_llm(fake_aws):
    import base64

    sid, chunks = _ready_session()
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 100
    fake_aws.llm.answer = json.dumps({"answer": "Trên bảng là E = kq/r².", "cited_chunks": [chunks[0]["no"]]})
    body = client.post(f"/api/sessions/{sid}/ask", json={
        "question": "công thức trên bảng là gì", "position_s": chunks[0]["start_s"],
        "frame": {"format": "jpeg", "data": base64.b64encode(jpeg).decode()},
    }, headers=S).json()
    assert body["grounded"]
    assert fake_aws.llm.images[0] == [jpeg]
    assert "ảnh khung hình video tại" in fake_aws.llm.prompts[0]


@pytest.mark.parametrize("data", ["không-phải-base64!!", "iVBORw0KGgo="])  # base64 sai, PNG thay vì JPEG
def test_ask_rejects_invalid_frame(fake_aws, data):
    sid, _ = _ready_session()
    r = client.post(f"/api/sessions/{sid}/ask", json={
        "question": "công thức trên bảng là gì", "position_s": 0, "frame": {"format": "jpeg", "data": data},
    }, headers=S)
    assert r.status_code == 422
    assert fake_aws.llm.prompts == []
