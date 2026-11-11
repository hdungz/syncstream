import importlib.util
import io
import json
import pathlib

import pytest
from botocore.exceptions import ClientError

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]


def load():
    spec = importlib.util.spec_from_file_location("transcribe_step", HERE.parent / "handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def error(code, message=""):
    return ClientError({"Error": {"Code": code, "Message": message}}, "op")


class FakeTranscribe:
    def __init__(self):
        self.jobs, self.started, self.deleted = {}, [], []

    def get_transcription_job(self, TranscriptionJobName):
        if TranscriptionJobName not in self.jobs:
            raise error("BadRequestException", "The requested job couldn't be found. Check the job name.")
        return {"TranscriptionJob": dict(self.jobs[TranscriptionJobName])}

    def start_transcription_job(self, **kw):
        if kw["TranscriptionJobName"] in self.jobs:
            raise error("ConflictException")
        self.started.append(kw)
        self.jobs[kw["TranscriptionJobName"]] = {"TranscriptionJobStatus": "IN_PROGRESS"}

    def delete_transcription_job(self, TranscriptionJobName):
        self.deleted.append(TranscriptionJobName)
        del self.jobs[TranscriptionJobName]


class FakeS3:
    def __init__(self):
        self.objects = {}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body


def item(word, start, end):
    return {"type": "pronunciation", "alternatives": [{"content": word}],
            "start_time": str(start), "end_time": str(end)}


def punct(p):
    return {"type": "punctuation", "alternatives": [{"content": p}]}


def sample(seconds=95):
    """Mỗi giây một từ, cứ 8 giây một câu."""
    items = []
    for t in range(seconds):
        items.append(item(f"từ{t}", t, t + 0.9))
        if t % 8 == 7:
            items.append(punct("."))
    return {"results": {"items": items}}


@pytest.fixture
def step(monkeypatch):
    module = load()
    t, s3 = FakeTranscribe(), FakeS3()
    monkeypatch.setattr(module, "_transcribe", lambda: t)
    monkeypatch.setattr(module, "_s3", lambda: s3)
    monkeypatch.setenv("RECORDINGS_BUCKET", "bucket")
    module.fake_transcribe, module.fake_s3 = t, s3
    return module


EVENT = {"session_id": "abc", "language": "vi-VN"}


def test_creates_job_once_and_reuses_it(step):
    assert step.handler(EVENT, None) == {"status": "IN_PROGRESS"}
    assert step.handler(EVENT, None) == {"status": "IN_PROGRESS"}
    started = step.fake_transcribe.started
    assert len(started) == 1  # Chạy lại không tạo job trùng.
    assert started[0]["TranscriptionJobName"] == "ss-abc"
    assert started[0]["Media"]["MediaFileUri"] == "s3://bucket/derived/abc/audio.m4a"
    assert started[0]["OutputKey"] == "derived/abc/transcribe.json"
    assert started[0]["LanguageCode"] == "vi-VN"


def test_failed_job_is_deleted_and_recreated(step):
    step.handler(EVENT, None)
    step.fake_transcribe.jobs["ss-abc"] = {"TranscriptionJobStatus": "FAILED", "FailureReason": "bad audio"}
    with pytest.raises(step.TranscriptionJobFailed, match="bad audio"):
        step.handler(EVENT, None)
    assert step.fake_transcribe.deleted == ["ss-abc"]
    # Lần retry hoặc Redrive: không còn job nên tạo job mới.
    assert step.handler(EVENT, None) == {"status": "IN_PROGRESS"}
    assert len(step.fake_transcribe.started) == 2


def test_completed_job_writes_transcript(step):
    step.handler(EVENT, None)
    step.fake_transcribe.jobs["ss-abc"] = {"TranscriptionJobStatus": "COMPLETED"}
    step.fake_s3.objects["derived/abc/transcribe.json"] = json.dumps(sample()).encode()
    result = step.handler(EVENT, None)
    assert result["status"] == "COMPLETED"
    transcript = json.loads(step.fake_s3.objects["derived/abc/transcript.json"])
    assert transcript["session_id"] == "abc"
    assert transcript["chunks"][0]["no"] == 0 and transcript["chunks"][0]["start_s"] == 0.0
    assert [c["no"] for c in transcript["chunks"]] == list(range(len(transcript["chunks"])))
    assert result["chunks"] == len(transcript["chunks"])
    assert transcript["duration_s"] == transcript["chunks"][-1]["end_s"] == 94.9
    # Gọi lại khi đã xong: ghi đè cùng nội dung, không tạo job.
    assert step.handler(EVENT, None) == result
    assert len(step.fake_transcribe.started) == 1


def test_throttle_maps_to_retryable_error(step, monkeypatch):
    def throttled(**kw):
        raise error("LimitExceededException", "too many jobs")
    monkeypatch.setattr(step.fake_transcribe, "start_transcription_job", throttled)
    with pytest.raises(step.TranscribeThrottled):
        step.handler(EVENT, None)


def test_chunks_end_at_sentences_around_30_seconds(step):
    out = step.chunk_transcript("abc", sample(200))
    chunks = out["chunks"]
    assert all(c["text"].endswith(".") for c in chunks[:-1])  # Cắt ở cuối câu.
    assert all(20 <= c["end_s"] - c["start_s"] <= 45 for c in chunks[:-1])
    assert " ".join(c["text"] for c in chunks).replace(".", "").split() == [f"từ{t}" for t in range(200)]


def test_long_sentence_is_split(step):
    items = [item(f"w{t}", t, t + 0.9) for t in range(100)]  # Không có dấu câu.
    chunks = step.chunk_transcript("abc", {"results": {"items": items}})["chunks"]
    assert all(c["end_s"] - c["start_s"] <= 45 for c in chunks)


def test_real_transcribe_output_from_spike(step):
    path = REPO / "spikes" / "s0.05" / "lecture-22m.json"
    if not path.exists():
        pytest.skip("Bản Transcribe thật của spike S0.05 không có trong repo")
    out = step.chunk_transcript("abc", json.loads(path.read_text()))
    lengths = [c["end_s"] - c["start_s"] for c in out["chunks"]]
    assert 1300 < out["duration_s"] < 1400  # Bài 22,5 phút.
    assert max(lengths) <= 45 and sorted(lengths)[len(lengths) // 2] >= 20
