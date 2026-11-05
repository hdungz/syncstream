from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from ..auth import CurrentUser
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


def status_of(s: SessionRow) -> Status:
    return Status(session_status=s.session_status, recording_status=s.recording_status,
                  processing_status=s.processing_status, updated_at=s.updated_at)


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
def get_broadcast(session_id: UUID, user: CurrentUser, db: Database) -> BroadcastOut:
    _, role = get_session_for(db, user, session_id)
    require_class_teacher(role)
    # TODO(S1.07): đọc ingest endpoint của kênh và stream key (ivs:GetStreamKey).
    return BroadcastOut(ingest_endpoint="rtmps://example.global-contribute.live-video.net:443/app/",
                        stream_key="sk_ap-south-1_MOCK")


@router.get("/{session_id}/playback", summary="URL phát trực tiếp kèm token, hoặc URL xem lại kèm signed cookie")
def get_playback(session_id: UUID, user: CurrentUser, response: Response, db: Database) -> PlaybackOut:
    s, _ = get_session_for(db, user, session_id)
    now = datetime.now(UTC)
    if s.session_status == SessionStatus.LIVE:
        # TODO(S1.08): ký token ES384 bằng khóa riêng trong Secrets Manager, hạn ngắn.
        return PlaybackOut(mode="live", url="https://example.live-video.net/api/video/v1/MOCK.m3u8?token=MOCK",
                           token="MOCK", expires_at=now + timedelta(minutes=10))
    if s.recording_status == RecordingStatus.RECORDED:
        # TODO(S2.x): đặt signed cookie CloudFront giới hạn theo thư mục kênh.
        response.set_cookie("CloudFront-Policy", "MOCK", secure=True, httponly=True, samesite="none")
        return PlaybackOut(mode="replay", url=f"https://example.cloudfront.net/ivs/MOCK/{s.id}/media/hls/master.m3u8",
                           expires_at=now + timedelta(hours=2))
    raise HTTPException(status.HTTP_409_CONFLICT, "Buổi học chưa phát và chưa có bản ghi")


@router.post("/{session_id}/chat-token", summary="Token IVS Chat; giáo viên có thêm quyền xóa tin và ngắt kết nối")
def chat_token(session_id: UUID, user: CurrentUser, db: Database) -> ChatTokenOut:
    _, role = get_session_for(db, user, session_id)
    caps = ["SEND_MESSAGE"] + (["DELETE_MESSAGE", "DISCONNECT_USER"] if role == Role.TEACHER else [])
    # TODO(S1.09): ivschat:CreateChatToken với userId = user.id.
    return ChatTokenOut(token="MOCK", session_expires_at=datetime.now(UTC) + timedelta(hours=3), capabilities=caps)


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
