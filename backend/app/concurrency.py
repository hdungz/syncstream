"""Giới hạn số request API xử lý cùng lúc trong một tiến trình bằng số kết nối của pool DB.

Handler đồng bộ chạy trong threadpool (40 luồng); sau khi handler xong, FastAPI còn cần một luồng nữa để kiểm
response, rồi mới đóng Session và trả kết nối. Khi số request đồng thời lớn hơn số kết nối, mọi luồng bị request
mới chiếm để chờ kết nối, còn kết nối bị giữ bởi request đang chờ luồng: hai bên chờ nhau tới hết thời gian chờ
(k6 400 người dùng 19–20/11: 51% lỗi trên AWS, 97–99% lỗi khi tái hiện ở máy, RDS rảnh, 20 kết nối
"idle in transaction"). Giữ số request đang xử lý ≤ số kết nối thì request nào đang chạy cũng có kết nối; request
vượt mức chờ trên event loop (không chiếm luồng), tải cao làm tăng độ trễ chứ không gây lỗi, và chính sách co giãn
theo số request thêm task.
"""

import asyncio

from .db.session import pool_capacity

# Đường dẫn không đụng DB, không xếp hàng (health check của ALB phải luôn trả lời ngay).
EXEMPT = {"/healthz"}


class ConcurrencyLimit:
    """ASGI middleware thuần (không dùng BaseHTTPMiddleware để không đổi cách stream response)."""

    def __init__(self, app, limit: int | None = None):
        self.app = app
        self.limit = limit
        self._sem: asyncio.Semaphore | None = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") in EXEMPT:
            return await self.app(scope, receive, send)
        if self._sem is None:
            self._sem = asyncio.Semaphore(self.limit or pool_capacity())
        async with self._sem:
            return await self.app(scope, receive, send)
