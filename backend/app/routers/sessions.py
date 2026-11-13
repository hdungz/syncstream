import logging
import os
import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from ..auth import CurrentUser
from ..aws import Aws
from ..db import repo
from ..db.models import SessionRow
from ..db.session import Database
from ..deps import get_session_for, require_class_teacher
from ..models import (
    AskIn,
    AskOut,
    BroadcastOut,
    ChatTokenOut,
    Chapter,
    Citation,
    PlaybackOut,
    ProcessingStatus,
    RecordingStatus,
    Role,
    SessionOut,
    SessionStatus,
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


    # Chỉ dọn tài nguyên khi recording đã hoàn tất.
    if s.recording_status == "RECORDED":
        if s.chat_room_arn:
            try:
                aws.delete_room(s.chat_room_arn)
            except Exception:
                logger.exception("Không xóa được IVS Chat Room của buổi %s", s.id)

        if s.channel_arn:
            try:
                aws.delete_channel(s.channel_arn)
            except Exception:
                logger.exception("Không xóa được IVS Channel của buổi %s", s.id)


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
            recording_prefix = s.recording_prefix
            if (not recording_prefix.startswith(channel_prefix) or ".." in recording_prefix.split("/")
                    or not recording_prefix.endswith("/")):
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
            playlist_url = f"https://{domain}/{recording_prefix}media/hls/master.m3u8"
        except Exception:
            logger.exception("Không thể tạo signed cookie xem lại cho buổi %s", s.id)
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không thể cấp quyền xem bản ghi") from None
        return PlaybackOut(mode="replay", url=playlist_url, expires_at=expires_at)
    raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học chưa phát và chưa có bản ghi")


@router.post("/{session_id}/chat-token", summary="Token IVS Chat; giáo viên có thêm quyền xóa tin và ngắt kết nối")
def chat_token(session_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> ChatTokenOut:
    s, role = get_session_for(db, user, session_id)
    if getattr(s.recording_status, "value", s.recording_status) == "RECORDED":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Buổi học đã kết thúc, phòng chat không còn hoạt động",
        )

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


@router.post("/{session_id}/ask", summary="Ask the Lecture (FR-15)")
def ask(session_id: UUID, body: AskIn, user: CurrentUser, db: Database) -> AskOut:
    s, _ = get_session_for(db, user, session_id)
    if s.processing_status != ProcessingStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bản ghi lời chưa sẵn sàng")
    # TODO(S3.x): full-text lấy tối đa 5 đoạn, gọi Lambda `ask`, kiểm tra cited_chunks có thật.
    words = {w for w in body.question.lower().split() if len(w) > 3}
    found = [ch for ch in s.chunks if words & set(ch.text.lower().split())][:5]
    if not found:
        return AskOut(grounded=False)
    return AskOut(grounded=True, answer=f"(mẫu) Theo bài giảng: {found[0].text}",
                  citations=[Citation(chunk_no=ch.no, start_s=ch.start_s) for ch in found[:2]])
