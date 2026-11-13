from fastapi import FastAPI

from .routers import classes, modules, sessions

app = FastAPI(
    title="SyncStream API",
    version="1.1.0",
    description="Hợp đồng API theo SRS v1.1 mục 6.6. Giai đoạn khung: dữ liệu mẫu trong bộ nhớ, "
                "xác thực tạm bằng header X-Debug-Role (teacher/student).",
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
)
app.include_router(classes.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(modules.router, prefix="/api")


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}
