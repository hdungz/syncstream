"""Ask the Lecture (FR-15, SRS 5.4) có biết học sinh đang xem tới đâu.

Ngữ cảnh gửi LLM: tóm tắt và mục lục chương của buổi, các đoạn quanh vị trí đang xem, và tối đa 5 đoạn full-text
khớp câu hỏi (kèm đoạn liền sau). LLM chỉ được trích mã đoạn đã gửi; API kiểm tra mã đoạn và lấy mốc thời gian từ DB.
Trả lời không có dẫn nguồn hợp lệ thì coi là không tìm thấy (quy tắc FR-15).
"""

import base64
import binascii
import json
import logging
import re
import time
from sqlalchemy.orm import Session

from .aws import AwsGateway, llm_object
from .db import repo
from .db.session import release
from .db.models import SessionRow
from .models import AskIn, AskOut, Citation

logger = logging.getLogger(__name__)

MAX_FRAME_BYTES = 1_500_000

# Đoạn quanh vị trí đang xem: từ 90 giây trước tới 20 giây sau (khoảng 4 đoạn 30 giây).
WATCH_BEFORE_S = 90
WATCH_AFTER_S = 20

# Từ dừng so trên chữ CÓ dấu (bỏ dấu thì "độ" trùng "đó", "điện" trùng "diễn").
STOPWORDS = set("""
à ạ ả ai anh bài bạn bị bởi các cái cần cho chỉ chứ chúng có cô của cùng cũng đã đang đây để đến đều đi đó được
gì giờ hả hay hãy hơn họ khi không là lại làm lắm mà mình mình nào này nên nếu nhé như những nhỉ nói ở ơi phải
qua ra rằng rồi rất sao sau sẽ so tại thầy thế thì thôi trên trong từ và vào vậy về vì với vừa xem em ạ ừ
một hai ba được đúng nữa đâu đấy thật cách lúc chỗ phần đoạn giảng
""".split())

SYSTEM_PROMPT = """Bạn là trợ giảng trả lời câu hỏi của học sinh về MỘT buổi học đã ghi hình. Bạn nhận tóm tắt buổi \
học, mục lục chương và các đoạn bản ghi lời (nhận dạng giọng nói tự động, có thể sai chính tả), mỗi dòng dạng \
`[12 07:30] nội dung` với 12 là mã đoạn, 07:30 là thời điểm. Phần "Đang xem" là chỗ học sinh đang dừng trong video: \
câu hỏi như "đoạn này", "cái vừa nói", "công thức này" là nói về phần đó. Có thể kèm ảnh khung hình video tại chỗ \
đang xem (bảng, slide, màn hình): dùng ảnh để đọc công thức, sơ đồ, chữ trên bảng và hiểu thầy cô đang chỉ vào đâu.

Quy tắc:
- Chỉ trả lời dựa trên các đoạn bản ghi lời được gửi; được dùng kiến thức chung để diễn đạt lại cho dễ hiểu, sửa lỗi \
nhận dạng giọng nói hiển nhiên (ví dụ "Epsilon R bình" là ε·r²) nhưng không thêm nội dung bài giảng không nói.
- Trả lời tiếng Việt, ngắn gọn (tối đa khoảng 150 từ), viết công thức bằng chữ thường dễ đọc. Không ghi mã đoạn hay \
mốc thời gian trong câu trả lời: hệ thống tự hiện dẫn nguồn từ `cited_chunks`.
- `cited_chunks` là các mã đoạn làm căn cứ cho câu trả lời, chỉ dùng mã có trong dữ liệu. Trả lời dựa vào ảnh thì \
trích các đoạn "Đang xem" tương ứng với lúc đó.
- Bài giảng không có thông tin để trả lời thì đặt "answer": null.

Gửi kết quả qua công cụ được cung cấp: {"answer": "…", "cited_chunks": [12, 13]} hoặc \
{"answer": null, "cited_chunks": []}."""

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": ["string", "null"],
                   "description": "Câu trả lời tiếng Việt; null nếu bài giảng không có thông tin."},
        "cited_chunks": {"type": "array", "items": {"type": "integer"},
                         "description": "Mã đoạn làm căn cứ, chỉ dùng mã có trong dữ liệu."},
    },
    "required": ["answer", "cited_chunks"],
}


def _clock(seconds: float) -> str:
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60:02d}:{rest % 60:02d}"


def keywords(text: str) -> list[str]:
    """Các từ của câu hỏi sau khi bỏ từ dừng (so trên chữ có dấu)."""
    return [w for w in re.findall(r"\w+", text.lower()) if w not in STOPWORDS]


def decode_frame(body: AskIn) -> bytes | None:
    """Ảnh khung hình hợp lệ (JPEG, tối đa 1,5 MB) hoặc None; ảnh sai thì ValueError để router trả 422."""
    if body.frame is None:
        return None
    try:
        image = base64.b64decode(body.frame.data, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Ảnh khung hình không đúng base64") from None
    if not image.startswith(b"\xff\xd8\xff"):
        raise ValueError("Ảnh khung hình phải là JPEG")
    if len(image) > MAX_FRAME_BYTES:
        raise ValueError("Ảnh khung hình quá 1,5 MB")
    return image


def build_prompt(s: SessionRow, body: AskIn, watching: list, relevant: list, has_frame: bool = False) -> str:
    lines = [f"# Buổi học: {s.title}"]
    if s.summary:
        lines += ["", "## Tóm tắt", s.summary.strip()]
    if s.chapters:
        lines += ["", "## Mục lục"] + [f"- {_clock(ch.start_s)} {ch.title}" for ch in s.chapters]
    if watching:
        lines += ["", f"## Đang xem (học sinh đang ở {_clock(body.position_s or 0)})"]
        lines += [f"[{ch.no} {_clock(ch.start_s)}] {' '.join(ch.text.split())}" for ch in watching]
    if relevant:
        lines += ["", "## Đoạn liên quan tới câu hỏi"]
        lines += [f"[{ch.no} {_clock(ch.start_s)}] {' '.join(ch.text.split())}" for ch in relevant]
    if body.history:
        lines += ["", "## Hội thoại trước"]
        for turn in body.history:
            lines += [f"Học sinh: {turn.question}", f"Trợ giảng: {turn.answer or '(không tìm thấy trong bài giảng)'}"]
    if has_frame:
        lines += ["", f"(Kèm theo là ảnh khung hình video tại {_clock(body.position_s or 0)}.)"]
    lines += ["", f"## Câu hỏi\n{body.question}"]
    return "\n".join(lines)


def parse_answer(data: dict) -> tuple[str | None, list[int]]:
    text = data.get("answer")
    text = " ".join(str(text).split()) if isinstance(text, str) and text.strip() else None
    cited = []
    for value in data.get("cited_chunks") or []:
        try:
            cited.append(int(value))
        except (TypeError, ValueError):
            continue
    return text, cited


def ask(db: Session, aws: AwsGateway, s: SessionRow, body: AskIn, frame: bytes | None = None) -> AskOut:
    """Trả AskOut. Lỗi gọi LLM thì ném lại để router trả 503 (câu hỏi gửi lại được)."""
    chunks = {ch.no: ch for ch in s.chunks}
    watching = []
    if body.position_s is not None:
        watching = [ch for ch in s.chunks
                    if ch.end_s > body.position_s - WATCH_BEFORE_S and ch.start_s <= body.position_s + WATCH_AFTER_S]
    # Câu hỏi nối tiếp ("cho ví dụ đi") thường thiếu từ khóa: tìm thêm bằng câu hỏi trước đó.
    query_words = keywords(body.question)
    if body.history:
        query_words += keywords(body.history[-1].question)
    watching_nos = {ch.no for ch in watching}
    relevant_nos: list[int] = []
    for no in repo.ask_candidates(db, s.id, query_words):
        for n in (no, no + 1):
            if n in chunks and n not in watching_nos and n not in relevant_nos:
                relevant_nos.append(n)
    relevant = [chunks[n] for n in sorted(relevant_nos)]
    if not watching and not relevant:
        return AskOut(grounded=False)  # SRS 5.4 bước 3: không có đoạn phù hợp thì không gọi LLM
    sent = watching_nos | set(relevant_nos)
    release(db)  # gọi Bedrock (tới 20 giây) không giữ kết nối DB
    started = time.monotonic()
    prompt = build_prompt(s, body, watching, relevant, has_frame=frame is not None)
    text, cited = parse_answer(llm_object(aws, SYSTEM_PROMPT, prompt, ANSWER_SCHEMA, "cited_chunks",
                                          images=[frame] if frame else None, log_name="ask_llm"))
    valid = sorted({no for no in cited if no in sent})
    logger.info(json.dumps({"message": "ask_llm", "session_id": str(s.id), "watching": len(watching),
                            "relevant": len(relevant), "frame_bytes": len(frame or b""), "cited": len(valid), "answered": bool(text),
                            "latency_s": round(time.monotonic() - started, 2)}))
    if not text or not valid:
        return AskOut(grounded=False)
    return AskOut(grounded=True, answer=text,
                  citations=[Citation(chunk_no=no, start_s=chunks[no].start_s) for no in valid])
