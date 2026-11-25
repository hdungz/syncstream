import logging
import os
import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from .. import ask_ai
from ..auth import CurrentUser
from ..aws import Aws
from ..db import repo
from ..db.models import SessionRow
from ..db.session import Database, release
from ..deps import get_session_for, require_class_teacher
from ..models import (
    AskIn,
    AskOut,
    BroadcastOut,
    ChatTokenOut,
    Chapter,
    PlaybackOut,
    ProcessingStatus,
    RecordingStatus,
    Role,
    SessionOut,
    SessionStatus,
    SessionSummary,
    SessionUpdate,
    Status,
    TranscriptChunk,
    TranscriptOut,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])
logger = logging.getLogger(__name__)


def status_of(s: SessionRow) -> Status:
    return Status(session_status=s.session_status, recording_status=s.recording_status,
                  processing_status=s.processing_status, updated_at=s.updated_at,
                  live_at=s.live_at, stream_online=s.stream_online)


@router.get("/{session_id}", summary="Thông tin buổi, ba trạng thái, tóm tắt, chương")
def get_session(session_id: UUID, user: CurrentUser, db: Database) -> SessionOut:
    s, _ = get_session_for(db, user, session_id)
    ready = s.processing_status == ProcessingStatus.READY
    chapters = [Chapter(title=ch.title, start_s=ch.start_s) for ch in s.chapters] if ready else []
    return SessionOut(id=s.id, class_id=s.class_id, title=s.title, scheduled_at=s.scheduled_at, status=status_of(s),
                      summary=s.summary if ready else None, chapters=chapters,
                      duration_s=s.duration_s, failed_step=s.failed_step)


@router.patch("/{session_id}", summary="Sửa tiêu đề hoặc giờ dự kiến (giáo viên của lớp)")
def update_session(session_id: UUID, body: SessionUpdate, user: CurrentUser, db: Database) -> SessionSummary:
    s, role = get_session_for(db, user, session_id)
    require_class_teacher(role)
    if body.title is None and body.scheduled_at is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Không có gì để sửa")
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tiêu đề không được để trống")
        s.title = body.title.strip()
    if body.scheduled_at is not None:
        s.scheduled_at = body.scheduled_at
    db.commit()
    db.refresh(s)
    return SessionSummary(id=s.id, class_id=s.class_id, title=s.title, scheduled_at=s.scheduled_at, status=status_of(s))


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Xóa buổi học (giáo viên của lớp)",
               description="Buổi chưa từng ghi hình: xóa hẳn cùng kênh IVS và phòng chat. Buổi đã có bản ghi: chỉ ẩn, "
                           "bản ghi gốc trên S3 giữ nguyên (FR-08). Đang phát hoặc đang lưu bản ghi: 409.")
def delete_session(session_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> Response:
    s, role = get_session_for(db, user, session_id)
    require_class_teacher(role)
    if s.session_status == SessionStatus.LIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học đang phát; hãy kết thúc buổi học trước khi xóa")
    if s.recording_status == RecordingStatus.RECORDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Đang lưu bản ghi; vui lòng thử lại sau ít phút")
    if s.recording_status != RecordingStatus.NONE:
        # RECORDED hoặc RECORDING_FAILED: có thể còn bản ghi trên S3 nên chỉ ẩn; pipeline và reconciler vẫn chạy.
        repo.hide_session(db, s.id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    channel_arn, room_arn, cleaned = s.channel_arn, s.chat_room_arn, s.ivs_cleaned_at
    release(db)  # gọi IVS không giữ kết nối DB
    if not cleaned:
        try:
            for arn, delete in ((room_arn, aws.delete_room), (channel_arn, aws.delete_channel)):
                if arn:
                    delete(arn)
        except Exception:
            logger.exception("Không xóa được kênh hoặc phòng chat của buổi %s", session_id)
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không xóa được kênh phát, vui lòng thử lại") from None
    if not repo.delete_session(db, session_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học vừa bắt đầu phát; hãy kết thúc buổi học trước khi xóa")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{session_id}/status", summary="Ba trạng thái, dùng cho polling mỗi 3 giây")
def get_status(session_id: UUID, user: CurrentUser, db: Database) -> Status:
    s, _ = get_session_for(db, user, session_id)
    return status_of(s)


@router.get("/{session_id}/broadcast", summary="Địa chỉ ingest và stream key (giáo viên của lớp)")
def get_broadcast(session_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> BroadcastOut:
    s, role = get_session_for(db, user, session_id)
    require_class_teacher(role)
    if not s.channel_arn:
        raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học chưa có kênh phát")
    if s.session_status == SessionStatus.ENDED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học đã kết thúc")
    try:
        channel = aws.get_channel(s.channel_arn)
        key = aws.get_stream_key(s.channel_arn)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không thể lấy thông tin phát trực tiếp") from None
    return BroadcastOut(ingest_endpoint=f"rtmps://{channel.ingest_endpoint}:443/app/", stream_key=key)


@router.post("/{session_id}/end", summary="Giáo viên kết thúc buổi học; rớt mạng không tự kết thúc buổi")
def end_session(session_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> Status:
    s, role = get_session_for(db, user, session_id)
    require_class_teacher(role)
    repo.end_session(db, s.id)
    db.refresh(s)
    # Kênh và phòng chat của buổi đã RECORDED do reconciler xóa (S2.09), một chỗ duy nhất có đánh dấu ivs_cleaned_at.
    if s.channel_arn:
        try:
            aws.end_broadcast(s.channel_arn)
        except Exception:
            # Buổi đã ENDED trong DB; luồng còn sót sẽ bị bỏ qua vì dispatcher không mở lại buổi.
            logger.exception("Không ngắt được luồng IVS của buổi %s", s.id)
    # Mảnh cuối đã đóng trước khi bấm kết thúc thì buổi RECORDED ngay ở đây, không còn sự kiện IVS nào
    # tới dispatcher: API phải tự khởi động pipeline (SRS 6.2). Lỗi thì reconciler khởi động lại sau.
    if (execution_input := repo.pipeline_input(db, s.id)) is not None:
        try:
            if arn := aws.start_pipeline(s.id, execution_input):
                repo.mark_processing(db, s.id, arn)
                db.refresh(s)
        except Exception:
            logger.exception("Không khởi động được pipeline của buổi %s", s.id)
    return status_of(s)


@router.get("/{session_id}/playback", summary="URL phát trực tiếp kèm token, hoặc URL xem lại kèm signed cookie")
def get_playback(session_id: UUID, user: CurrentUser, db: Database, aws: Aws, response: Response) -> PlaybackOut:
    s, _ = get_session_for(db, user, session_id)
    prefixes = repo.recording_prefixes(db, s.id) if s.recording_status == RecordingStatus.RECORDED else []
    release(db)  # GetChannel và ký token không cần giữ kết nối DB
    if s.session_status == SessionStatus.LIVE:
        if not s.channel_arn:
            raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học chưa có kênh phát")
        try:
            channel = aws.get_channel(s.channel_arn)
            token, expires_at = aws.sign_playback_token(s.channel_arn, 600)
        except Exception:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không thể lấy token xem trực tiếp") from None
        return PlaybackOut(mode="live", url=f"{channel.playback_url}?token={token}",
                           token=token, expires_at=expires_at)
    if s.recording_status == RecordingStatus.RECORDED:
        try:
            match = re.fullmatch(r"arn:aws:ivs:[^:]+:(\d{12}):channel/([^/]+)", s.channel_arn or "")
            if not match or not s.recording_prefix:
                raise ValueError("Thiếu ARN kênh hoặc đường dẫn bản ghi")
            account_id, channel_id = match.groups()
            channel_prefix = f"ivs/v1/{account_id}/{channel_id}/"
            # Mảnh đầu tiên luôn là recording_prefix; buổi cũ chưa có session_recordings thì chỉ có mảnh này.
            fragments = [s.recording_prefix, *(p for p in prefixes if p != s.recording_prefix)]
            for prefix in fragments:
                if not prefix.startswith(channel_prefix) or ".." in prefix.split("/") or not prefix.endswith("/"):
                    raise ValueError("Đường dẫn bản ghi không thuộc thư mục kênh")

            domain = os.environ["CLOUDFRONT_DOMAIN"].removeprefix("https://").rstrip("/")
            if not domain or "/" in domain:
                raise ValueError("CLOUDFRONT_DOMAIN không hợp lệ")
            cookie_path = f"/{channel_prefix}"
            resource = f"https://{domain}/{channel_prefix}*"
            cookies, expires_at = aws.sign_cloudfront_cookies(resource, 7200)
            for name, value in cookies.items():
                response.set_cookie(name, value, max_age=7200, expires=expires_at, path=cookie_path,
                                    secure=True, httponly=True, samesite="lax")
            playlists = [f"https://{domain}/{prefix}media/hls/master.m3u8" for prefix in fragments]
        except Exception:
            logger.exception("Không thể tạo signed cookie xem lại cho buổi %s", s.id)
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không thể cấp quyền xem bản ghi") from None
        return PlaybackOut(mode="replay", url=playlists[0], fragment_urls=playlists, expires_at=expires_at)
    raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học chưa phát và chưa có bản ghi")


@router.post("/{session_id}/chat-token", summary="Token IVS Chat; giáo viên có thêm quyền xóa tin và ngắt kết nối")
def chat_token(session_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> ChatTokenOut:
    s, role = get_session_for(db, user, session_id)
    release(db)  # Cognito và IVS Chat không cần giữ kết nối DB
    # S2.09: phòng chat của buổi đã RECORDED bị reconciler xóa; trả 409 thay vì gọi IVS Chat rồi lỗi 502.
    if s.recording_status == RecordingStatus.RECORDED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học đã kết thúc, phòng chat không còn hoạt động")

    caps = ["SEND_MESSAGE"] + (["DELETE_MESSAGE", "DISCONNECT_USER"] if role == Role.TEACHER else [])
    if not s.chat_room_arn:
        raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học chưa có phòng chat")
    try:
        name = aws.display_name(user.username)
        token, expires_at = aws.create_chat_token(s.chat_room_arn, user.id, name, caps)
    except Exception:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không thể lấy token phòng chat") from None
    return ChatTokenOut(token=token, session_expires_at=expires_at, capabilities=caps)


@router.get("/{session_id}/transcript", summary="Các đoạn bản ghi lời có mốc thời gian")
def get_transcript(session_id: UUID, user: CurrentUser, db: Database) -> TranscriptOut:
    s, _ = get_session_for(db, user, session_id)
    if s.processing_status != ProcessingStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bản ghi lời chưa sẵn sàng")
    return TranscriptOut(session_id=s.id, duration_s=s.duration_s or 0.0, chunks=[
        TranscriptChunk(no=ch.no, start_s=ch.start_s, end_s=ch.end_s, text=ch.text) for ch in s.chunks
    ])


@router.post("/{session_id}/ask", summary="Ask the Lecture (FR-15)",
             description="Trả lời câu hỏi về một buổi READY, chỉ dựa trên bản ghi lời, dẫn nguồn theo đoạn. "
                         "`position_s`: các đoạn quanh chỗ đang xem luôn được gửi kèm làm ngữ cảnh.",
             responses={503: {"description": "Không gọi được LLM, gửi lại câu hỏi sau"}})
def ask(session_id: UUID, body: AskIn, user: CurrentUser, db: Database, aws: Aws) -> AskOut:
    s, _ = get_session_for(db, user, session_id)
    if s.processing_status != ProcessingStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bản ghi lời chưa sẵn sàng")
    try:
        frame = ask_ai.decode_frame(body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    try:
        return ask_ai.ask(db, aws, s, body, frame)
    except Exception as exc:  # noqa: BLE001 - lỗi LLM (hết giờ, throttle, JSON sai) đều cho gửi lại
        # Lý do lỗi của LLM (bị cắt, không gọi tool, hết giờ, throttle) không chứa nội dung bài giảng.
        logger.warning("ask_llm_failed session=%s error=%s detail=%s", session_id, type(exc).__name__,
                       str(exc)[:200])
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Trợ giảng chưa trả lời được câu này, vui lòng hỏi lại") from None
