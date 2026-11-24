from fastapi import FastAPI

from .concurrency import ConcurrencyLimit
from .routers import classes, modules, sessions

app = FastAPI(
    title="SyncStream API",
    version="1.1.0",
    description="Hợp đồng API theo SRS v1.1 mục 6.6. Giai đoạn khung: dữ liệu mẫu trong bộ nhớ, "
                "xác thực tạm bằng header X-Debug-Role (teacher/student).",
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
)
app.add_middleware(ConcurrencyLimit)
app.include_router(classes.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(modules.router, prefix="/api")


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict:
    # async: chạy thẳng trên event loop, không xếp hàng sau các request đồng bộ đang chờ kết nối DB trong
    # threadpool; nếu không, lúc quá tải health check của ALB hết giờ và ECS thay task đang chạy (k6 19/11).
    return {"ok": True}
