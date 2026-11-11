# IVS dispatcher — S1.09

Lambda Python 3.12, arm64; entry point `handler.handler`. Xử lý `Stream Start/End`,
`Recording Start/End` và hai sự kiện lỗi ghi hình. Đọc ARN từ `resources[0]`, khóa
hàng theo `channel_arn`, rồi cập nhật bằng SQL có điều kiện trong một transaction.

**Buổi học chỉ kết thúc khi giáo viên bấm** (`POST /api/sessions/{id}/end`, từ 07/11/2026).
OBS rớt mạng rồi phát lại vẫn là cùng một buổi:

| Sự kiện | Tác dụng |
|---|---|
| `Stream Start` | `SCHEDULED` → `LIVE` (lần đầu, đặt `live_at`); `stream_online = true` |
| `Stream End` | `stream_online = false`; **không** đổi `session_status` |
| `Recording Start` | `NONE` → `RECORDING`; thêm một dòng `session_recordings` (mảnh đang ghi) |
| `Recording End` / lỗi | Đóng mảnh (`ENDED` hoặc `FAILED`); nếu buổi đã `ENDED` và không còn mảnh mở thì chốt `RECORDED` (có ít nhất một mảnh tốt) hoặc `RECORDING_FAILED` |

Sự kiện tín hiệu cũ hơn `stream_state_at` bị bỏ qua (đến muộn không ghi đè). Sự kiện tín
hiệu sau khi buổi `ENDED` bị bỏ qua. Mảnh đã đóng không mở lại khi `Recording Start` đến
muộn. Một buổi có thể có nhiều mảnh (OBS rớt lâu hơn cửa sổ nối 60 giây của IVS);
`recording_prefix` là mảnh đầu tiên, giai đoạn 2 nối các mảnh thành một bản xem lại.
Câu SQL chốt ghi hình (`FINALIZE_RECORDING_SQL`) có bản giống hệt trong
`backend/app/db/repo.py`, vì API cũng chốt khi giáo viên bấm kết thúc sau mảnh cuối.

Mốc thời gian lấy từ `event.time`; `updated_at = now()` chỉ khi có thay đổi.
Prefix S3 được thêm `/` ở cuối. Giao lặp một sự kiện không thay đổi hàng.

Mỗi sự kiện ghi một dòng JSON có `event_type`, `event_name`, `channel_arn`,
`session_id`, `changed`; lỗi ghi hình dùng ERROR. Kênh/sự kiện lạ là no-op.
Sau mỗi sự kiện ghi hình (đã commit), nếu buổi `RECORDED` mà `processing_status = NOT_STARTED`
thì `start_pipeline` khởi động execution `ss-{session_id}` rồi đặt `PROCESSING` (S2.01). Sự kiện giao
lại cũng thử khởi động, nên lần StartExecution lỗi được làm lại; tên cố định nên không trùng. Không có
`STATE_MACHINE_ARN` thì chỉ log `would_start_execution`.

Cùng thư mục (dùng chung kết nối và câu SQL trong `handler.py`): `publish.py` (S2.04),
`status_sync.py`, `reconciler.py` (S2.05). Xem `pipeline/README.md`.

Kết nối PostgreSQL được dùng lại với autocommit tắt. Khi kết nối lỗi, Lambda
đóng kết nối và trả lỗi để cơ chế retry giao lại sự kiện; lần gọi sau kết nối lại.
Lỗi SQL/validation rollback toàn bộ transaction. Không retry commit mơ hồ trong
cùng invocation. Secret được cache từ lần dùng DB đầu tiên đến hết cold start.

## Biến môi trường

| Biến | Mặc định / ý nghĩa |
|---|---|
| `DATABASE_URL` | Tùy chọn cho test/local; ưu tiên hơn toàn bộ `DB_*`, không gọi AWS. Nhận `postgresql://` hoặc `postgresql+psycopg://`. |
| `DB_HOST` | Bắt buộc nếu thiếu URL; hostname RDS. |
| `DB_PORT` | `5432`. |
| `DB_NAME` | Bắt buộc nếu thiếu URL. |
| `DB_SSLMODE` | `require`. |
| `DB_SECRET_ARN` | Bắt buộc nếu thiếu URL; SecretString JSON có `username`, `password`. |

`requirements.txt` chỉ chứa psycopg 3; boto3 có sẵn trong Lambda runtime. Đóng
gói psycopg binary cho **Linux arm64 / Python 3.12**. Lambda chạy trong VPC có
đường tới RDS và Secrets Manager (VPC endpoint hoặc NAT), quyền
`secretsmanager:GetSecretValue` trên secret. Cấu hình concurrency theo giới hạn
tài khoản ≤10; thư mục này không thay đổi hạ tầng.

## Kiểm thử

Tại repo root, cần uv và Docker đang chạy:

```bash
UV_CACHE_DIR="$PWD/pipeline/lambdas/dispatcher/.uv-cache" \
PYTHONDONTWRITEBYTECODE=1 \
uv run --python 3.12 --with pytest --with "psycopg[binary]" --with boto3 \
  pytest -q -p no:cacheprovider pipeline/lambdas/dispatcher/tests
```

Fixture chạy `postgres:17` qua Docker CLI với cổng ngẫu nhiên, chờ DB sẵn sàng,
rồi gọi lệnh migration backend đã tài liệu hóa:
`DATABASE_URL=... uv run --frozen --directory backend python -m app.db.migrate`.
Môi trường uv của migration và cache nằm trong thư mục dispatcher, không sửa
backend. Mỗi test DB tạo lớp + buổi học riêng và dọn lại; container được xóa cuối
phiên. Docker không truy cập được thì test DB skip kèm lý do. boto3 client bị
chặn hoặc mock; không gọi AWS thật.

Các test kiểm tra luồng thường, duplicate, sự kiện trễ/đảo thứ tự, prefix phụ,
lỗi ghi hình, kênh/sự kiện lạ, timestamp và kết nối lại.

Định dạng sự kiện đã đối chiếu với [Using Amazon EventBridge with IVS](https://docs.aws.amazon.com/ivs/latest/LowLatencyUserGuide/eventbridge.html):
stream dùng `detail.event_name`; recording dùng `detail.recording_status`,
`recording_s3_key_prefix`, `recording_s3_bucket_name`, `recording_status_reason`.
