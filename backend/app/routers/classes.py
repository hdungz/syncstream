import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from .. import search_ai
from ..auth import CurrentUser, Teacher
from ..aws import Aws
from ..db import repo
from ..db.models import ClassRow, SessionRow
from ..db.session import Database, release
from ..deps import get_class_for, require_class_teacher
from ..models import (
    ClassCreate,
    ClassJoin,
    ClassOut,
    Role,
    SearchOut,
    SessionCreate,
    SessionSummary,
    Status,
)

router = APIRouter(prefix="/classes", tags=["classes"])
logger = logging.getLogger(__name__)


def to_out(c: ClassRow, role: Role) -> ClassOut:
    return ClassOut(id=c.id, name=c.name, join_code=c.join_code if role == Role.TEACHER else None,
                    my_role=role, created_at=c.created_at)


def to_summary(s: SessionRow) -> SessionSummary:
    return SessionSummary(id=s.id, class_id=s.class_id, title=s.title, scheduled_at=s.scheduled_at,
                          status=Status(session_status=s.session_status, recording_status=s.recording_status,
                                        processing_status=s.processing_status, updated_at=s.updated_at))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Tạo lớp (giáo viên)")
def create_class(body: ClassCreate, user: Teacher, db: Database) -> ClassOut:
    c = repo.create_class(db, body.name, user.id)
    return to_out(c, Role.TEACHER)


@router.post("/join", summary="Ghi danh bằng mã lớp (học sinh)")
def join_class(body: ClassJoin, user: CurrentUser, db: Database) -> ClassOut:
    if user.role != Role.STUDENT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ học sinh")
    row = repo.join_class(db, body.join_code, user.id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mã lớp không đúng")
    return to_out(*row)


@router.get("", summary="Các lớp của tôi")
def my_classes(user: CurrentUser, db: Database) -> list[ClassOut]:
    return [to_out(c, role) for c, role in repo.my_classes(db, user.id)]


@router.get("/{class_id}/sessions", summary="Danh sách buổi học")
def list_sessions(class_id: UUID, user: CurrentUser, db: Database) -> list[SessionSummary]:
    get_class_for(db, user, class_id)
    rows = repo.list_sessions(db, class_id)
    return [to_summary(s) for s in rows]


@router.post("/{class_id}/sessions", status_code=status.HTTP_201_CREATED,
             summary="Tạo buổi học, kèm kênh IVS và phòng chat (giáo viên của lớp)")
def create_session(class_id: UUID, body: SessionCreate, user: CurrentUser, db: Database,
                   aws: Aws) -> SessionSummary:
    _, role = get_class_for(db, user, class_id)
    require_class_teacher(role)
    s = repo.create_session(db, class_id, body)
    channel_arn = room_arn = None
    try:
        channel_arn = aws.create_channel(s.id, class_id).arn
        room_arn = aws.create_room(s.id, class_id)
        s.channel_arn, s.chat_room_arn = channel_arn, room_arn
        db.commit()
    except Exception:
        db.rollback()
        # Attempt both compensations even if one fails. Never log AWS response bodies/secrets.
        for arn, delete in ((room_arn, aws.delete_room), (channel_arn, aws.delete_channel)):
            if arn:
                try:
                    delete(arn)
                except Exception:
                    logger.error("Không thể thu hồi tài nguyên AWS: %s", arn)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Không thể tạo kênh phát và phòng chat, vui lòng thử lại") from None
    return to_summary(s)


@router.get("/{class_id}/search", summary="Tìm trong bản ghi lời các buổi của lớp (FR-13)",
            description="`hits`: các đoạn khớp chữ (full-text). `moments`: LLM chọn tối đa 5 khoảng thời gian "
                        "thật sự nói về từ khóa trong các đoạn full-text tìm được, mốc thời gian lấy từ DB.")
def search(class_id: UUID, user: CurrentUser, db: Database, aws: Aws,
           q: str = Query(min_length=2, max_length=100)) -> SearchOut:
    get_class_for(db, user, class_id)
    hits = repo.search(db, class_id, q)
    candidates = repo.search_candidates(db, class_id, q)
    release(db)  # gọi Bedrock không giữ kết nối DB
    status, moments = search_ai.find_moments(aws, class_id, q, candidates)
    return SearchOut(q=q, hits=hits, moments=moments, ai_status=status)
