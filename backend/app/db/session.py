import os
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from .config import database_url


def pool_capacity() -> int:
    """Số kết nối tối đa một tiến trình API mở tới RDS (pool + overflow)."""
    return int(os.getenv("DB_POOL_SIZE", "10")) + int(os.getenv("DB_MAX_OVERFLOW", "10"))


@lru_cache(maxsize=4)
def _engine(url: str) -> Engine:
    # Mỗi task API giữ tối đa DB_POOL_SIZE + DB_MAX_OVERFLOW kết nối (mặc định 20 khi chạy ở máy; trên AWS đặt 5 + 3
    # để 6 task là 48, dưới max_connections 79 của RDS db.t4g.micro và còn chỗ cho các Lambda). Hết kết nối thì chờ DB_POOL_TIMEOUT giây rồi báo lỗi
    # thay vì chờ 30 giây mặc định, để tải vượt sức không kéo theo mọi request khác (k6 400 người dùng, 19/11).
    return create_engine(
        url, pool_pre_ping=True,
        pool_size=int(os.getenv("DB_POOL_SIZE", "10")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
        pool_timeout=float(os.getenv("DB_POOL_TIMEOUT", "10")),
    )


def get_engine() -> Engine:
    return _engine(database_url().render_as_string(hide_password=False))


def release(db: Session) -> None:
    """Kết thúc transaction để trả kết nối về pool trước khi gọi dịch vụ ngoài (IVS, Cognito, Bedrock).

    Route chỉ đọc DB rồi gọi AWS không nên giữ kết nối trong lúc chờ: mỗi request trong giới hạn của
    app/concurrency.py giữ một suất bằng một kết nối, gọi Bedrock có thể mất tới 20 giây. Session dùng
    expire_on_commit=False nên các đối tượng đã đọc vẫn dùng được sau commit.
    """
    db.commit()


async def get_db() -> AsyncIterator[Session]:
    # Tạo và đóng Session trên event loop, không chiếm luồng của threadpool (xem app/concurrency.py).
    db = Session(get_engine(), expire_on_commit=False)
    try:
        yield db
    finally:
        db.close()


Database = Annotated[Session, Depends(get_db)]
