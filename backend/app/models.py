"""Model request/response theo SRS v1.1 mục 6. Sửa ở đây là sửa hợp đồng API: mở PR và báo cả nhóm."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Role(StrEnum):
    TEACHER = "teacher"
    STUDENT = "student"


# --- Trạng thái buổi học (SRS 6.1) ---


class SessionStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    LIVE = "LIVE"
    ENDED = "ENDED"


class RecordingStatus(StrEnum):
    NONE = "NONE"
    RECORDING = "RECORDING"
    RECORDED = "RECORDED"
    RECORDING_FAILED = "RECORDING_FAILED"


class ProcessingStatus(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


# --- Lớp học ---


class ClassCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200, examples=["Điện toán đám mây - Nhóm 1"])


class ClassJoin(BaseModel):
    join_code: str = Field(min_length=6, max_length=12, examples=["K7Q2XM"])


class ClassOut(BaseModel):
    id: UUID
    name: str
    join_code: str | None = Field(None, description="Chỉ trả cho giáo viên của lớp")
    my_role: Role
    created_at: datetime


# --- Buổi học ---


class SessionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200, examples=["Tuần 9: Auto Scaling"])
    scheduled_at: datetime


class Status(BaseModel):
    session_status: SessionStatus
    recording_status: RecordingStatus
    processing_status: ProcessingStatus
    updated_at: datetime
    live_at: datetime | None = Field(None, description="Lần đầu IVS báo bắt đầu phát; đồng hồ trực tiếp đếm từ đây")
    stream_online: bool = Field(False, description="OBS đang có tín hiệu; false khi rớt mạng mà buổi vẫn LIVE")


class Chapter(BaseModel):
    title: str
    start_s: float = Field(description="Mốc thời gian, PUBLISH đổi từ start_chunk")


class SessionSummary(BaseModel):
    id: UUID
    class_id: UUID
    title: str
    scheduled_at: datetime
    status: Status


class SessionOut(SessionSummary):
    summary: str | None = Field(None, description="Có khi processing_status = READY")
    chapters: list[Chapter] = []
    duration_s: float | None = None
    failed_step: str | None = Field(None, description="Bước lỗi khi processing_status = FAILED")


class BroadcastOut(BaseModel):
    ingest_endpoint: str = Field(examples=["rtmps://a1b2c3.global-contribute.live-video.net:443/app/"])
    stream_key: str


class PlaybackOut(BaseModel):
    mode: Literal["live", "replay"]
    url: str = Field(description="live: URL IVS kèm token; replay: URL CloudFront của playlist")
    token: str | None = Field(None, description="Token xem ES384, chỉ có khi mode = live")
    expires_at: datetime
    # Khi mode = replay, API đặt signed cookie CloudFront trong header Set-Cookie.


class ChatTokenOut(BaseModel):
    token: str
    session_expires_at: datetime
    capabilities: list[Literal["SEND_MESSAGE", "DELETE_MESSAGE", "DISCONNECT_USER"]]


# --- Bản ghi lời, tìm kiếm, hỏi đáp (SRS 6.5) ---


class TranscriptChunk(BaseModel):
    no: int
    start_s: float
    end_s: float
    text: str


class TranscriptOut(BaseModel):
    session_id: UUID
    duration_s: float
    chunks: list[TranscriptChunk]


class SearchHit(BaseModel):
    session_id: UUID
    session_title: str
    chunk_no: int
    start_s: float
    snippet: str = Field(description="Đoạn văn có từ khóa, đánh dấu bằng <b>…</b>")
    rank: float


class SearchMoment(BaseModel):
    """Một khoảng thời gian bài giảng nói về từ khóa, do LLM chọn trong các đoạn full-text tìm được (FR-13)."""
    session_id: UUID
    session_title: str
    start_s: float = Field(description="Đầu đoạn bản ghi lời đầu tiên của khoảng")
    end_s: float = Field(description="Cuối đoạn bản ghi lời cuối cùng của khoảng")
    title: str = Field(description="Tên ngắn của nội dung trong khoảng, ví dụ \"Công thức cường độ điện trường\"")
    explanation: str = Field(description="1–2 câu: bài giảng nhắc tới từ khóa thế nào trong khoảng này")
    chunk_nos: list[int] = Field(description="Các đoạn bản ghi lời làm nguồn, đã kiểm tra là có thật")


class SearchOut(BaseModel):
    q: str
    hits: list[SearchHit] = Field(description="Các đoạn khớp chữ (full-text), giữ để dự phòng")
    moments: list[SearchMoment] = Field(default=[], description="Khoảng thời gian liên quan nhất, xếp theo độ liên quan")
    ai_status: Literal["ok", "not_found", "unavailable"] = Field(
        "unavailable", description="ok: có moments; not_found: LLM không thấy đoạn nào thật sự nói về từ khóa; "
                                   "unavailable: không gọi được LLM, chỉ có hits")


class AskTurn(BaseModel):
    question: str = Field(max_length=500)
    answer: str | None = Field(None, max_length=2000)


class AskFrame(BaseModel):
    """Khung hình video tại chỗ đang xem, web chụp từ trình phát lúc gửi câu hỏi. Không lưu lại."""
    format: Literal["jpeg"] = "jpeg"
    data: str = Field(max_length=2_100_000, description="Ảnh JPEG mã hóa base64, tối đa 1,5 MB sau khi giải mã")


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500, examples=["Target tracking khác step scaling thế nào?"])
    position_s: float | None = Field(None, ge=0, description="Vị trí đang xem (giây); các đoạn quanh đó luôn được "
                                                             "gửi kèm để hỏi được \"đoạn này\", \"công thức vừa rồi\"")
    history: list[AskTurn] = Field([], max_length=4, description="Tối đa 4 lượt hỏi đáp gần nhất, cho câu hỏi nối tiếp")
    frame: AskFrame | None = Field(None, description="Khung hình đang xem, để đọc bảng, slide, công thức trên hình")


class Citation(BaseModel):
    chunk_no: int
    start_s: float


class AskOut(BaseModel):
    grounded: bool
    answer: str | None = Field(None, description="null khi không tìm thấy trong bài giảng")
    citations: list[Citation] = []
