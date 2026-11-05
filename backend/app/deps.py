"""Kiểm tra quyền trên lớp và buổi học (FR-02). Mọi route đi qua các hàm này, không tự kiểm tra."""

from uuid import UUID

from fastapi import HTTPException, status

from . import store
from .auth import User
from .models import Role


def get_class_for(user: User, class_id: UUID) -> store.ClassRow:
    c = store.classes.get(class_id)
    # Người ngoài lớp nhận 404, không phải 403, để không lộ lớp có tồn tại hay không.
    if c is None or user.id not in c.members:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy lớp")
    return c


def get_session_for(user: User, session_id: UUID) -> tuple[store.SessionRow, Role]:
    s = store.sessions.get(session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy buổi học")
    c = store.classes[s.class_id]
    if user.id not in c.members:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy buổi học")
    return s, c.members[user.id]


def require_class_teacher(role: Role) -> None:
    if role != Role.TEACHER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ giáo viên của lớp")
