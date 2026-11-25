"""Tìm kiếm có LLM (FR-13): full-text lọc ứng viên, LLM chọn khoảng thời gian thật sự nói về từ khóa.

LLM chỉ được trỏ tới các đoạn có trong danh sách gửi đi (mã `B{buổi}#{số đoạn}`); mọi mốc thời gian lấy từ DB,
không lấy từ chữ LLM viết, nên kết quả không thể dẫn tới thời điểm bịa. Kết quả giữ trong bộ nhớ 10 phút theo
(lớp, câu tìm, danh sách đoạn ứng viên) để tìm lại không gọi LLM lần nữa; bản ghi lời đổi thì danh sách đổi theo.
"""

import json
import logging
import time
from collections import OrderedDict
from threading import Lock
from uuid import UUID

from .aws import AwsGateway, llm_object
from .models import SearchMoment

logger = logging.getLogger(__name__)

MAX_MOMENTS = 5
CACHE_TTL_S = 600
CACHE_SIZE = 256
_cache: OrderedDict[tuple, tuple[float, str, list[SearchMoment]]] = OrderedDict()
_cache_lock = Lock()

SYSTEM_PROMPT = """Bạn giúp học sinh tìm chỗ bài giảng nói về một từ khóa. Bạn nhận từ khóa và các đoạn bản ghi lời \
(nhận dạng giọng nói tự động, có thể sai chính tả) của nhiều buổi học; mỗi dòng có dạng `[B1#12 07:30] nội dung`, \
trong đó B1 là mã buổi, 12 là số đoạn, 07:30 là thời điểm.

Hãy chọn tối đa 5 khoảng thời gian mà bài giảng THẬT SỰ giảng, giải thích, đưa công thức, ví dụ hoặc bài tập về từ \
khóa. Bỏ qua chỗ chỉ nhắc lướt qua hoặc chỉ trùng chữ mà khác nghĩa. Mỗi khoảng gồm các đoạn liền nhau của CÙNG một \
buổi. Xếp khoảng liên quan nhất lên đầu.

Gửi kết quả qua công cụ được cung cấp, dạng:
{"moments": [{"session": "B1", "from": 12, "to": 14, "title": "tên ngắn của nội dung, tối đa 8 từ", \
"explanation": "1–2 câu tiếng Việt: bài giảng nói gì về từ khóa ở đây"}]}
Không có chỗ nào thật sự nói về từ khóa thì trả {"moments": []}. Chỉ dùng mã buổi và số đoạn có trong dữ liệu."""

MOMENTS_SCHEMA = {
    "type": "object",
    "properties": {
        "moments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "session": {"type": "string", "description": "Mã buổi, ví dụ B1"},
                    "from": {"type": "integer", "description": "Số đoạn đầu"},
                    "to": {"type": "integer", "description": "Số đoạn cuối"},
                    "title": {"type": "string", "description": "Tên ngắn, tối đa 8 từ"},
                    "explanation": {"type": "string", "description": "1–2 câu: bài giảng nói gì về từ khóa"},
                },
                "required": ["session", "from", "to", "title", "explanation"],
            },
        },
    },
    "required": ["moments"],
}


def _clock(seconds: float) -> str:
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60:02d}:{rest % 60:02d}"


def build_prompt(q: str, candidates: list[dict]) -> tuple[str, dict[str, dict]]:
    """Trả (nội dung gửi LLM, bảng mã buổi -> {session_id, title, chunks: {no: row}})."""
    sessions: dict[str, dict] = {}
    by_id: dict[UUID, str] = {}
    lines = [f"Từ khóa: {q}", ""]
    for row in candidates:
        label = by_id.get(row["session_id"])
        if label is None:
            label = by_id[row["session_id"]] = f"B{len(by_id) + 1}"
            sessions[label] = {"session_id": row["session_id"], "title": row["session_title"], "chunks": {}}
            lines.append(f"## {label}: {row['session_title']}")
        sessions[label]["chunks"][row["no"]] = row
        text = " ".join(row["text"].split())
        lines.append(f"[{label}#{row['no']} {_clock(row['start_s'])}] {text}")
    return "\n".join(lines), sessions


def parse_moments(data: dict, sessions: dict[str, dict]) -> list[SearchMoment]:
    """Chỉ giữ khoảng hợp lệ: mã buổi có thật, from <= to, mọi đoạn trong khoảng đều đã gửi đi."""
    items = data.get("moments") or []
    moments: list[SearchMoment] = []
    seen: set[tuple[str, int]] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        session = sessions.get(str(item.get("session", "")).strip())
        try:
            first, last = int(item["from"]), int(item["to"])
        except (KeyError, TypeError, ValueError):
            continue
        if session is None or first > last:
            continue
        nos = list(range(first, last + 1))
        if any(no not in session["chunks"] for no in nos):
            continue
        label = str(item.get("session")).strip()
        if any((label, no) in seen for no in nos):
            continue
        seen.update((label, no) for no in nos)
        title = " ".join(str(item.get("title") or "").split())[:120]
        explanation = " ".join(str(item.get("explanation") or "").split())[:600]
        if not explanation:
            continue
        chunks = session["chunks"]
        moments.append(SearchMoment(
            session_id=session["session_id"], session_title=session["title"],
            start_s=chunks[first]["start_s"], end_s=chunks[last]["end_s"],
            title=title or session["title"], explanation=explanation, chunk_nos=nos,
        ))
        if len(moments) == MAX_MOMENTS:
            break
    return moments


def find_moments(aws: AwsGateway, class_id: UUID, q: str,
                 candidates: list[dict]) -> tuple[str, list[SearchMoment]]:
    """Trả (ai_status, moments). Không có ứng viên thì not_found; LLM lỗi thì unavailable (web vẫn có hits)."""
    if not candidates:
        return "not_found", []
    key = (class_id, " ".join(q.lower().split()),
           tuple((str(row["session_id"]), row["no"], len(row["text"])) for row in candidates))
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached and cached[0] > now:
            _cache.move_to_end(key)
            return cached[1], cached[2]
    prompt, sessions = build_prompt(q, candidates)
    started = time.monotonic()
    try:
        moments = parse_moments(llm_object(aws, SYSTEM_PROMPT, prompt, MOMENTS_SCHEMA, "moments",
                                           log_name="search_llm"), sessions)
    except Exception as exc:  # noqa: BLE001 - mọi lỗi LLM đều chỉ làm mất phần moments, không làm hỏng tìm kiếm
        logger.warning(json.dumps({"message": "search_llm_failed", "class_id": str(class_id),
                                   "error": type(exc).__name__, "detail": str(exc)[:300]}, ensure_ascii=False))
        return "unavailable", []
    status = "ok" if moments else "not_found"
    logger.info(json.dumps({"message": "search_llm", "class_id": str(class_id), "candidates": len(candidates),
                            "moments": len(moments), "latency_s": round(time.monotonic() - started, 2)}))
    with _cache_lock:
        _cache[key] = (now + CACHE_TTL_S, status, moments)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return status, moments
