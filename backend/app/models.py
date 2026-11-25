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


class SessionUpdate(BaseModel):
    """Sửa buổi học: chỉ gửi trường cần đổi."""
    title: str | None = Field(None, min_length=1, max_length=200)
    scheduled_at: datetime | None = None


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
    url: str = Field(description="live: URL IVS kèm token; replay: URL CloudFront của playlist mảnh ghi hình đầu tiên")
    fragment_urls: list[str] = Field(
        default_factory=list,
        description="Chỉ khi mode = replay: playlist của từng mảnh ghi hình theo thứ tự (mảnh đầu là `url`). "
                    "Nhiều hơn một mảnh khi giáo viên mất kết nối quá 60 giây; web nối thành một dòng thời gian, "
                    "khớp với bản ghi lời (SRS 5.5)")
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


# --- Modules kiểu Canvas (S3) ---

ModuleItemKind = Literal["text", "file", "link", "session", "assignment"]


class FileRef(BaseModel):
    """File đã tải lên bucket tài liệu bằng URL lấy từ `POST /classes/{id}/uploads`."""
    key: str = Field(max_length=500)
    name: str = Field(min_length=1, max_length=200)


class ModuleIn(BaseModel):
    title: str = Field(min_length=1, max_length=200, examples=["Tuần 1: Điện trường"])


class ModulePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    position: int | None = Field(None, ge=0, description="Vị trí mới (0 là đầu tiên)")


class ModuleItemIn(BaseModel):
    kind: ModuleItemKind
    title: str = Field(min_length=1, max_length=200)
    body: str | None = Field(None, max_length=20000, description="Nội dung (text) hoặc đề bài (assignment)")
    url: str | None = Field(None, max_length=2000, pattern=r"^https?://", description="Bắt buộc với link")
    file: FileRef | None = Field(None, description="Bắt buộc với file; không bắt buộc với assignment (file đề)")
    session_id: UUID | None = Field(None, description="Bắt buộc với session; buổi phải thuộc lớp")
    due_at: datetime | None = None
    points: float | None = Field(None, ge=0, le=1000)


class ModuleItemPatch(BaseModel):
    """Chỉ đổi các trường có gửi; gửi null để xóa (body, url, due_at, points)."""
    title: str | None = Field(None, min_length=1, max_length=200)
    body: str | None = Field(None, max_length=20000)
    url: str | None = Field(None, max_length=2000, pattern=r"^https?://")
    due_at: datetime | None = None
    points: float | None = Field(None, ge=0, le=1000)
    module_id: UUID | None = Field(None, description="Chuyển sang mục khác cùng lớp")
    position: int | None = Field(None, ge=0)


class SubmissionOut(BaseModel):
    id: UUID
    item_id: UUID
    student_name: str
    text: str | None
    file_name: str | None
    file_size: int | None
    submitted_at: datetime
    late: bool = Field(description="Nộp sau hạn")
    grade: float | None
    feedback: str | None
    graded_at: datetime | None


class ModuleItemOut(BaseModel):
    id: UUID
    module_id: UUID
    position: int
    kind: ModuleItemKind
    title: str
    body: str | None
    url: str | None
    file_name: str | None
    file_size: int | None
    session_id: UUID | None
    session_title: str | None
    session_scheduled_at: datetime | None
    due_at: datetime | None
    points: float | None
    my_submission: SubmissionOut | None = Field(None, description="Học sinh: bài nộp của mình")
    submission_count: int | None = Field(None, description="Giáo viên: số bài đã nộp")


class ModuleOut(BaseModel):
    id: UUID
    title: str
    position: int
    items: list[ModuleItemOut]


class UploadIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=200)
    content_type: str = Field(max_length=200)
    size: int = Field(gt=0, le=50 * 1024 * 1024, description="Byte, tối đa 50 MB")
    purpose: Literal["material", "submission"]
    item_id: UUID | None = Field(None, description="Bắt buộc khi purpose = submission")


class UploadOut(BaseModel):
    url: str = Field(description="PUT file lên URL này (hết hạn sau 15 phút) với đúng các header trong `headers`")
    headers: dict[str, str]
    key: str


class FileUrlOut(BaseModel):
    url: str
    expires_at: datetime


class SubmissionIn(BaseModel):
    text: str | None = Field(None, max_length=20000)
    file: FileRef | None = None


class GradeIn(BaseModel):
    grade: float | None = Field(None, ge=0, le=1000)
    feedback: str | None = Field(None, max_length=5000)
