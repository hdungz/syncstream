"""Xác thực access token Cognito; header mẫu chỉ bật trong môi trường phát triển."""

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import WithJsonSchema

from .models import Role

DEMO_TEACHER = "00000000-0000-0000-0000-00000000000a"
DEMO_STUDENT = "00000000-0000-0000-0000-00000000000b"
bearer = HTTPBearer(auto_error=False)

# Giữ mô tả header mẫu trong hợp đồng cũ; khi chạy, sub là chuỗi bất kỳ.
DebugUser = Annotated[str | None, WithJsonSchema({
    "anyOf": [{"type": "string", "format": "uuid"}, {"type": "null"}],
})]
DebugRole = Annotated[str | None, WithJsonSchema({
    "anyOf": [{"$ref": "#/components/schemas/Role"}, {"type": "null"}],
})]


@dataclass(frozen=True)
class User:
    id: str
    role: Role
    username: str


@lru_cache(maxsize=4)
def jwks_client(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", cache_jwk_set=True, timeout=5)


def unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Token không hợp lệ hoặc đã hết hạn",
                         headers={"WWW-Authenticate": "Bearer"})


def current_user(
    x_debug_user: Annotated[DebugUser, Header()] = None,
    x_debug_role: Annotated[DebugRole, Header()] = None,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None,
) -> User:
    if os.getenv("DEBUG_AUTH", "0") == "1":
        try:
            role = Role(x_debug_role or Role.STUDENT)
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Vai trò không hợp lệ") from None
        user_id = x_debug_user or (DEMO_TEACHER if role == Role.TEACHER else DEMO_STUDENT)
        return User(user_id, role, user_id)

    pool = os.getenv("COGNITO_USER_POOL_ID")
    client_id = os.getenv("COGNITO_CLIENT_ID")
    if credentials is None or not pool or not client_id:
        raise unauthorized()
    issuer = f"https://cognito-idp.{os.getenv('AWS_REGION_NAME', 'ap-south-1')}.amazonaws.com/{pool}"
    try:
        key = jwks_client(issuer).get_signing_key_from_jwt(credentials.credentials)
        claims = jwt.decode(
            credentials.credentials, key.key, algorithms=["RS256"], issuer=issuer,
            # Access token dùng client_id; aud có thể xuất hiện khi resource binding được bật.
            options={"verify_aud": False, "require": ["iss", "exp", "sub", "token_use", "client_id"]},
        )
        if claims["token_use"] != "access" or claims["client_id"] != client_id or not claims["sub"]:
            raise unauthorized()
    except (jwt.PyJWTError, TypeError, ValueError):
        raise unauthorized() from None
    groups = claims.get("cognito:groups", [])
    role = Role.TEACHER if isinstance(groups, list) and "teacher" in groups else Role.STUDENT
    username = claims.get("username", claims["sub"])
    if not isinstance(username, str) or not username:
        raise unauthorized()
    return User(claims["sub"], role, username)


CurrentUser = Annotated[User, Depends(current_user)]


def require_teacher(user: CurrentUser) -> User:
    if user.role != Role.TEACHER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ giáo viên")
    return user


Teacher = Annotated[User, Depends(require_teacher)]
