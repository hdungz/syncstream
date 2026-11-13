import http.server
import importlib.util
import io
import json
import pathlib
import sys
import threading

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class FakeS3:
    def __init__(self):
        self.objects = {}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body


def transcript(n=20):
    return {"session_id": "abc", "duration_s": n * 30.0,
            "chunks": [{"no": i, "start_s": i * 30.0, "end_s": i * 30.0 + 29, "text": f"đoạn {i}"} for i in range(n)]}


GOOD = {"summary": "Buổi học về đệ quy.", "chapters": [
    {"title": "Mở đầu", "start_chunk": 0}, {"title": "Ví dụ", "start_chunk": 5}, {"title": "Bài tập", "start_chunk": 12}]}


@pytest.fixture
def summarize(monkeypatch):
    llm = load("llm")
    module = load("handler")
    s3 = FakeS3()
    s3.objects["derived/abc/transcript.json"] = json.dumps(transcript()).encode()
    monkeypatch.setattr(module, "_s3", lambda: s3)
    monkeypatch.setenv("RECORDINGS_BUCKET", "bucket")
    module.fake_s3, module.llm_module = s3, llm
    return module


def reply(module, monkeypatch, text):
    calls = []

    def fake(system, user):
        calls.append(user)
        return text, {"provider": "fake", "model": "m"}
    monkeypatch.setattr(module.llm, "complete_json", fake)
    return calls


def test_writes_summary(summarize, monkeypatch):
    calls = reply(summarize, monkeypatch, "```json\n" + json.dumps(GOOD, ensure_ascii=False) + "\n```")
    assert summarize.handler({"session_id": "abc"}, None) == {"chapters": 3}
    assert json.loads(summarize.fake_s3.objects["derived/abc/summary.json"]) == GOOD
    assert "[0] đoạn 0" in calls[0] and "[19] đoạn 19" in calls[0]


@pytest.mark.parametrize("bad", [
    {"chapters": GOOD["chapters"]},                                              # thiếu tóm tắt
    {**GOOD, "chapters": GOOD["chapters"][:2]},                                  # dưới 3 chương
    {**GOOD, "chapters": [{"title": "a", "start_chunk": i} for i in range(13)]},  # quá 12 chương
    {**GOOD, "chapters": [{"title": "a", "start_chunk": 1}, *GOOD["chapters"][1:]]},  # không bắt đầu từ 0
    {**GOOD, "chapters": [GOOD["chapters"][0], {"title": "b", "start_chunk": 99}, GOOD["chapters"][2]]},  # đoạn không có
    {**GOOD, "chapters": [GOOD["chapters"][0], GOOD["chapters"][2], GOOD["chapters"][1]]},  # không tăng dần
    {**GOOD, "chapters": [GOOD["chapters"][0], {"title": "b", "start_chunk": "5"}, GOOD["chapters"][2]]},
])
def test_invalid_output_is_retryable(summarize, monkeypatch, bad):
    reply(summarize, monkeypatch, json.dumps(bad))
    with pytest.raises(summarize.InvalidModelOutput):
        summarize.handler({"session_id": "abc"}, None)
    assert "derived/abc/summary.json" not in summarize.fake_s3.objects


def test_not_json_is_retryable(summarize, monkeypatch):
    reply(summarize, monkeypatch, "Xin lỗi, tôi không làm được.")
    with pytest.raises(summarize.InvalidModelOutput):
        summarize.handler({"session_id": "abc"}, None)


def test_short_lecture_allows_fewer_chapters(summarize, monkeypatch):
    summarize.fake_s3.objects["derived/abc/transcript.json"] = json.dumps(transcript(2)).encode()
    reply(summarize, monkeypatch, json.dumps({"summary": "Ngắn.", "chapters": [
        {"title": "A", "start_chunk": 0}, {"title": "B", "start_chunk": 1}]}))
    assert summarize.handler({"session_id": "abc"}, None) == {"chapters": 2}


def test_chapter_count_scales_with_length(summarize):
    assert summarize.chapter_bounds(2) == (2, 2)
    assert summarize.chapter_bounds(14) == (3, 4)      # bài 7 phút
    assert summarize.chapter_bounds(120) == (3, 12)    # bài 60 phút


def test_duplicate_start_chunk_is_merged(summarize):
    out = summarize.validate({"summary": "S", "chapters": [
        {"title": "A", "start_chunk": 0}, {"title": "B", "start_chunk": 5},
        {"title": "B2", "start_chunk": 5}, {"title": "C", "start_chunk": 10}]}, 14)
    assert out["chapters"] == [{"title": "A", "start_chunk": 0}, {"title": "B", "start_chunk": 5},
                               {"title": "C", "start_chunk": 10}]


def test_decreasing_start_chunk_still_rejected(summarize):
    with pytest.raises(summarize.InvalidModelOutput):
        summarize.validate({"summary": "S", "chapters": [
            {"title": "A", "start_chunk": 0}, {"title": "B", "start_chunk": 6},
            {"title": "C", "start_chunk": 3}]}, 14)


# --- Lớp gọi model: API kiểu OpenAI qua một server HTTP cục bộ ---

class Handler(http.server.BaseHTTPRequestHandler):
    status, body, seen = 200, b"", []

    def do_POST(self):
        Handler.seen.append((self.path, self.headers["Authorization"],
                             json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(Handler.status)
        self.end_headers()
        self.wfile.write(Handler.body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch, summarize):
    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-test")
    monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{httpd.server_port}/v1/")
    monkeypatch.setattr(summarize.llm_module, "_api_key", lambda: "sk-test")
    Handler.seen = []
    yield summarize.llm_module
    httpd.shutdown()


def test_openai_compatible_call(server):
    Handler.status, Handler.body = 200, json.dumps(
        {"choices": [{"message": {"content": "{\"a\": 1}"}}], "usage": {"total_tokens": 9}}).encode()
    text, meta = server.complete_json("sys", "user")
    assert text == '{"a": 1}' and meta["usage"] == {"total_tokens": 9} and meta["model"] == "gpt-test"
    path, auth, body = Handler.seen[0]
    assert path == "/v1/chat/completions" and auth == "Bearer sk-test"
    assert body["response_format"] == {"type": "json_object"} and body["messages"][0]["content"] == "sys"


@pytest.mark.parametrize("status,error", [(429, "LlmRateLimited"), (503, "LlmUnavailable"), (401, "LlmAuthError")])
def test_http_errors_map_to_named_errors(server, status, error):
    Handler.status, Handler.body = status, b'{"error": "x"}'
    with pytest.raises(getattr(server, error)):
        server.complete_json("sys", "user")


def test_other_4xx_keeps_response_detail(server):
    Handler.status, Handler.body = 400, b'{"error": "model not supported"}'
    with pytest.raises(server.LlmBadRequest, match="HTTP 400: .*model not supported"):
        server.complete_json("sys", "user")


def test_rate_limit_propagates_from_handler(server, summarize, capsys):
    Handler.status, Handler.body = 429, b"slow down"
    with pytest.raises(server.LlmRateLimited) as info:
        summarize.handler({"session_id": "abc"}, None)
    # Step Functions retry theo tên lớp lỗi.
    assert type(info.value).__name__ == "LlmRateLimited"
    assert '"LlmRateLimited": 1' in capsys.readouterr().out  # metric EMF


def test_bedrock_provider_by_config(summarize, monkeypatch):
    llm = summarize.llm_module

    class FakeBedrock:
        def converse(self, **kw):
            self.kw = kw
            return {"output": {"message": {"content": [{"text": "{\"ok\": true}"}]}}, "usage": {"inputTokens": 3}}
    fake = FakeBedrock()
    monkeypatch.setattr(llm, "_bedrock", lambda: fake)
    monkeypatch.setenv("LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("LLM_MODEL", "global.anthropic.claude-haiku-4-5-20251001-v1:0")
    text, meta = llm.complete_json("sys", "user")
    assert text == '{"ok": true}' and meta["provider"] == "bedrock"
    assert fake.kw["modelId"] == "global.anthropic.claude-haiku-4-5-20251001-v1:0"
