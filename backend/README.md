# SyncStream API

FastAPI, chạy trên ECS Fargate sau ALB nội bộ. Hợp đồng API theo SRS v1.1 mục 6.6.

**Giai đoạn hiện tại (S0.10): khung.** Đủ 13 endpoint, dữ liệu mẫu trong bộ nhớ, xác thực tạm. Các chỗ cần nối với AWS đánh dấu `TODO(Sx.xx)` theo mã việc trong sheet.

## Chạy local

Cần [uv](https://docs.astral.sh/uv/).

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload
```

- Tài liệu và thử API: http://127.0.0.1:8000/api/docs
- Spec: http://127.0.0.1:8000/api/openapi.json

## Xác thực tạm

Gửi header `X-Debug-Role: teacher` hoặc `student`. Không gửi thì mặc định là học sinh mẫu. Muốn giả làm người khác thì thêm `X-Debug-User: <uuid>`. Phần này thay bằng JWT của Cognito ở S1.04.

Dữ liệu mẫu có 1 lớp (giáo viên và học sinh mẫu đã ghi danh) với 3 buổi:

| Buổi | Trạng thái | Dùng để dựng |
|---|---|---|
| Tuần 9: Auto Scaling | ENDED, RECORDED, READY | Trang xem lại: tóm tắt, chương, bản ghi lời, tìm kiếm, hỏi đáp |
| Tuần 10: Giám sát với CloudWatch | ENDED, RECORDED, PROCESSING | Trạng thái đang xử lý, polling |
| Tuần 11: Kiến trúc serverless | SCHEDULED | Trang giáo viên lấy stream key |

## Cấu trúc

| File | Nội dung |
|---|---|
| `app/models.py` | Model Pydantic, chính là hợp đồng. Sửa ở đây thì mở PR và báo cả nhóm |
| `app/routers/` | Route theo nhóm `classes`, `sessions` |
| `app/deps.py` | Kiểm tra quyền trên lớp và buổi (FR-02). Người ngoài lớp nhận 404 |
| `app/store.py` | Kho dữ liệu mẫu, thay bằng RDS ở S1.06 |
| `openapi.json` | Spec đã sinh, commit để Frontend dùng |

## Cập nhật spec sau khi sửa model

```bash
uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))" > openapi.json
```

## Test

```bash
uv run pytest -q
```
