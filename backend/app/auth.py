"""Xác thực tạm cho giai đoạn khung.

TODO(S1.04): thay bằng kiểm tra JWT của Cognito (chữ ký, issuer, audience, hạn), lấy user id từ `sub`
và vai trò từ `cognito:groups`. Đến lúc đó, header X-Debug-User / X-Debug-Role chỉ dùng khi DEBUG_AUTH=1.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status

from .models import Role

DEMO_TEACHER = UUID("00000000-0000-0000-0000-00000000000a")
DEMO_STUDENT = UUID("00000000-0000-0000-0000-00000000000b")


@dataclass(frozen=True)
class User:
    id: UUID
    role: Role


def current_user(
    x_debug_user: Annotated[UUID | None, Header()] = None,
    x_debug_role: Annotated[Role | None, Header()] = None,
) -> User:
    role = x_debug_role or Role.STUDENT
    uid = x_debug_user or (DEMO_TEACHER if role == Role.TEACHER else DEMO_STUDENT)
    return User(id=uid, role=role)


CurrentUser = Annotated[User, Depends(current_user)]


def require_teacher(user: CurrentUser) -> User:
    if user.role != Role.TEACHER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ giáo viên")
    return user


Teacher = Annotated[User, Depends(require_teacher)]
