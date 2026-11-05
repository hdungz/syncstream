"""Kiểm tra quyền trên lớp và buổi học (FR-02). Mọi route đi qua các hàm này, không tự kiểm tra."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .auth import User
from .db import repo
from .db.models import ClassRow, SessionRow
from .models import Role


def get_class_for(db: Session, user: User, class_id: UUID) -> tuple[ClassRow, Role]:
    row = repo.class_for(db, class_id, user.id)
    # Người ngoài lớp nhận 404, không phải 403, để không lộ lớp có tồn tại hay không.
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy lớp")
    return row


def get_session_for(db: Session, user: User, session_id: UUID) -> tuple[SessionRow, Role]:
    row = repo.session_for(db, session_id, user.id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy buổi học")
    return row


def require_class_teacher(role: Role) -> None:
    if role != Role.TEACHER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ giáo viên của lớp")
