from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, status

from .. import store
from ..auth import CurrentUser, Teacher
from ..deps import get_class_for, require_class_teacher
from ..models import (
    ClassCreate,
    ClassJoin,
    ClassOut,
    Role,
    SearchHit,
    SearchOut,
    SessionCreate,
    SessionSummary,
    Status,
)

router = APIRouter(prefix="/classes", tags=["classes"])


def to_out(c: store.ClassRow, role: Role) -> ClassOut:
    return ClassOut(id=c.id, name=c.name, join_code=c.join_code if role == Role.TEACHER else None,
                    my_role=role, created_at=c.created_at)


def to_summary(s: store.SessionRow) -> SessionSummary:
    return SessionSummary(id=s.id, class_id=s.class_id, title=s.title, scheduled_at=s.scheduled_at,
                          status=Status(session_status=s.session_status, recording_status=s.recording_status,
                                        processing_status=s.processing_status, updated_at=s.updated_at))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Tạo lớp (giáo viên)")
def create_class(body: ClassCreate, user: Teacher) -> ClassOut:
    c = store.ClassRow(uuid4(), body.name, store.new_join_code(), datetime.now(UTC), {user.id: Role.TEACHER})
    store.classes[c.id] = c
    return to_out(c, Role.TEACHER)


@router.post("/join", summary="Ghi danh bằng mã lớp (học sinh)")
def join_class(body: ClassJoin, user: CurrentUser) -> ClassOut:
    if user.role != Role.STUDENT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ học sinh")
    c = next((c for c in store.classes.values() if c.join_code == body.join_code.upper()), None)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mã lớp không đúng")
    c.members.setdefault(user.id, Role.STUDENT)
    return to_out(c, c.members[user.id])


@router.get("", summary="Các lớp của tôi")
def my_classes(user: CurrentUser) -> list[ClassOut]:
    return [to_out(c, c.members[user.id]) for c in store.classes.values() if user.id in c.members]


@router.get("/{class_id}/sessions", summary="Danh sách buổi học")
def list_sessions(class_id: UUID, user: CurrentUser) -> list[SessionSummary]:
    get_class_for(user, class_id)
    rows = sorted((s for s in store.sessions.values() if s.class_id == class_id), key=lambda s: s.scheduled_at)
    return [to_summary(s) for s in rows]


@router.post("/{class_id}/sessions", status_code=status.HTTP_201_CREATED,
             summary="Tạo buổi học, kèm kênh IVS và phòng chat (giáo viên của lớp)")
def create_session(class_id: UUID, body: SessionCreate, user: CurrentUser) -> SessionSummary:
    c = get_class_for(user, class_id)
    require_class_teacher(c.members[user.id])
    # TODO(S1.07): tạo kênh IVS (authorized, LOW, BASIC, recording configuration) và phòng IVS Chat, lưu ARN.
    s = store.SessionRow(uuid4(), class_id, body.title, body.scheduled_at)
    store.sessions[s.id] = s
    return to_summary(s)


@router.get("/{class_id}/search", summary="Tìm từ khóa trong bản ghi lời các buổi của lớp (FR-13)")
def search(class_id: UUID, user: CurrentUser, q: str = Query(min_length=2, max_length=100)) -> SearchOut:
    get_class_for(user, class_id)
    # TODO(S2.x): full-text PostgreSQL (`simple` + `unaccent`), ts_rank, ts_headline.
    needle = q.lower()
    hits = [
        SearchHit(session_id=s.id, session_title=s.title, chunk_no=ch.no, start_s=ch.start_s,
                  snippet=ch.text, rank=1.0)
        for s in store.sessions.values() if s.class_id == class_id
        for ch in s.chunks if needle in ch.text.lower()
    ]
    return SearchOut(q=q, hits=hits[:20])
