"""SUMMARIZE: Lambda `summarize` (S2.03; Kiến trúc mục 3; SRS 6.5).

Đọc `derived/{session_id}/transcript.json`, gọi LLM một lần lấy tóm tắt và chương, kiểm tra cấu trúc
rồi ghi đè `derived/{session_id}/summary.json`. Không đụng RDS (việc của PUBLISH).

JSON sai cấu trúc thì báo `InvalidModelOutput` để Step Functions gọi lại (2 lần). Lỗi giới hạn tốc độ,
lỗi mạng của nhà cung cấp báo `LlmRateLimited`, `LlmUnavailable` (xem llm.py).

Biến môi trường: RECORDINGS_BUCKET và cấu hình LLM_* trong llm.py. Entry point: handler.handler.
Reserved concurrency 3 đặt ở hạ tầng (S2.06).
"""

import json
import logging
import os
import sys
import time
from functools import cache

import boto3

import llm
from llm import LlmAuthError, LlmRateLimited, LlmUnavailable  # noqa: F401 - tên lỗi cho Step Functions

LOGGER = logging.getLogger("syncstream.summarize")
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False
if not LOGGER.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(_h)

MIN_CHAPTERS, MAX_CHAPTERS = 3, 12

SYSTEM_PROMPT = (
    "Bạn là trợ giảng. Bạn nhận bản ghi lời tự động của một buổi học bằng tiếng Việt, đã chia thành các "
    "đoạn đánh số [0], [1], … Bản ghi lời có thể sai chính tả hoặc nghe nhầm từ; hãy hiểu theo ngữ cảnh. "
    "Chỉ trả về DUY NHẤT một object JSON, không thêm chữ nào khác."
)

USER_TEMPLATE = (
    "Hãy viết tóm tắt buổi học và chia mục lục chương.\n"
    'Định dạng: {{"summary": "<5-8 câu tiếng Việt>", '
    '"chapters": [{{"title": "<tiêu đề ngắn>", "start_chunk": <số thứ tự đoạn>}}]}}\n'
    "Yêu cầu: tóm tắt đủ 5-8 câu, sửa các từ nghe nhầm theo ngữ cảnh; từ {min_ch} đến {max_ch} chương, "
    "mỗi chương gom một chủ đề lớn; start_chunk là số của một đoạn có thật, tăng dần, mỗi chương bắt đầu ở "
    "một đoạn khác nhau; chương đầu tiên có start_chunk = 0.\n\n{chunks}"
)


class InvalidModelOutput(Exception):
    """Model trả JSON sai cấu trúc SRS 6.5; Step Functions gọi lại."""


def _log(level=logging.INFO, **fields):
    LOGGER.log(level, json.dumps({"level": logging.getLevelName(level), **fields}, ensure_ascii=False, default=str))


@cache
def _s3():
    return boto3.client("s3")


CHUNKS_PER_CHAPTER = 3


def chapter_bounds(n_chunks):
    """Số chương theo độ dài bài: khoảng 1 chương mỗi 3 đoạn (1,5 phút), từ 3 tới 12.
    Bài rất ngắn không đủ đoạn cho 3 chương thì giảm số chương tối thiểu."""
    low = min(MIN_CHAPTERS, n_chunks)
    high = max(low, min(MAX_CHAPTERS, n_chunks // CHUNKS_PER_CHAPTER))
    return low, min(high, n_chunks)


def validate(result, n_chunks):
    """Kiểm tra theo SRS 6.5; trả bản đã làm sạch hoặc báo InvalidModelOutput."""
    if not isinstance(result, dict):
        raise InvalidModelOutput("không phải object")
    summary = result.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise InvalidModelOutput("thiếu summary")
    chapters = result.get("chapters")
    if not isinstance(chapters, list):
        raise InvalidModelOutput(f"chapters không phải danh sách: {chapters!r}")
    clean, previous = [], -1
    for chapter in chapters:
        title = chapter.get("title") if isinstance(chapter, dict) else None
        start = chapter.get("start_chunk") if isinstance(chapter, dict) else None
        if not isinstance(title, str) or not title.strip():
            raise InvalidModelOutput("chương thiếu title")
        if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start < n_chunks:
            raise InvalidModelOutput(f"start_chunk không phải mã đoạn có thật: {start!r}")
        if start == previous:
            continue  # Chương trùng đoạn bắt đầu với chương trước: gộp vào chương trước (giữ tiêu đề đầu).
        if start < previous:
            raise InvalidModelOutput("start_chunk phải tăng dần")
        previous = start
        clean.append({"title": title.strip(), "start_chunk": start})
    low, high = chapter_bounds(n_chunks)
    if not low <= len(clean) <= high:
        raise InvalidModelOutput(f"cần {low}-{high} chương, nhận {len(clean)}")
    if clean[0]["start_chunk"] != 0:
        raise InvalidModelOutput("chương đầu phải bắt đầu từ đoạn 0")
    return {"summary": summary.strip(), "chapters": clean}


def build_prompt(transcript):
    low, high = chapter_bounds(len(transcript["chunks"]))
    chunks = "\n".join(f"[{c['no']}] {c['text']}" for c in transcript["chunks"])
    return USER_TEMPLATE.format(min_ch=low, max_ch=high, chunks=chunks)


def handler(event, context):
    session_id = str(event["session_id"])
    bucket = os.environ["RECORDINGS_BUCKET"]
    prefix = f"derived/{session_id}/"
    transcript = json.loads(_s3().get_object(Bucket=bucket, Key=prefix + "transcript.json")["Body"].read())
    n_chunks = len(transcript["chunks"])
    if n_chunks == 0:
        raise ValueError("transcript.json không có đoạn nào")

    try:
        text, meta = llm.complete_json(SYSTEM_PROMPT, build_prompt(transcript))
    except LlmRateLimited:
        # Embedded Metric Format: đếm số lần nhà cung cấp giới hạn tốc độ (Kiến trúc mục 8, NFR-04).
        print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{
            "Namespace": "SyncStream/Pipeline", "Dimensions": [[]],
            "Metrics": [{"Name": "LlmRateLimited", "Unit": "Count"}]}]},
            "LlmRateLimited": 1, "session_id": session_id}))
        raise

    try:
        summary = validate(llm.parse_json_object(text), n_chunks)
    except (ValueError, InvalidModelOutput) as e:
        _log(logging.WARNING, session_id=session_id, message="invalid_model_output", error=str(e),
             output=text[:500], **meta)
        raise InvalidModelOutput(str(e)) from e

    _s3().put_object(Bucket=bucket, Key=prefix + "summary.json",
                     Body=json.dumps(summary, ensure_ascii=False).encode(), ContentType="application/json")
    _log(session_id=session_id, message="summary_written", chunks=n_chunks,
         chapters=len(summary["chapters"]), **meta)
    return {"chapters": len(summary["chapters"])}
