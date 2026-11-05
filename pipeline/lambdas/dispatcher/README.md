# IVS dispatcher — S1.09

Lambda Python 3.12, arm64; entry point `handler.handler`. Xử lý `Stream Start/End`,
`Recording Start/End` và hai sự kiện lỗi ghi hình. Đọc ARN từ `resources[0]`, khóa
hàng theo `channel_arn`, rồi cập nhật bằng SQL có điều kiện trong một transaction.
Trạng thái chỉ tiến lên; cho phép bỏ qua LIVE/RECORDING khi thiếu sự kiện.
`RECORDED` và `RECORDING_FAILED` là trạng thái cuối. `processing_status` giữ nguyên.

Mốc thời gian lấy từ `event.time`; `updated_at = now()` chỉ khi có thay đổi.
Prefix S3 được thêm `/` ở cuối. Giữ bản ghi đầu tiên; một lần giao `Recording End`
có prefix khác sẽ tăng `extra_recording_count` và ghi WARNING. Schema hiện tại chỉ
lưu prefix đầu tiên nên **giao lặp một prefix phụ vẫn tăng bộ đếm**; muốn khử lặp
trường hợp này giữa các Lambda cần thêm bảng lưu prefix đã đếm. Giao lặp prefix
đầu tiên không thay đổi hàng hay `updated_at`.

Mỗi sự kiện ghi một dòng JSON có `event_type`, `event_name`, `channel_arn`,
`session_id`, `changed`; lỗi ghi hình dùng ERROR. Kênh/sự kiện lạ là no-op.
Sau lần chuyển sang RECORDED và commit, chỗ `TODO(S2.01)` chỉ log
`would_start_execution`, tên `ss-{session_id}`; chưa gọi Step Functions.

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
