# SyncStream API

FastAPI, SQLAlchemy 2 và PostgreSQL 17, chạy trên ECS Fargate sau ALB nội bộ. Hợp đồng API theo SRS v1.1 mục 6.6. Dữ liệu lưu trong PostgreSQL; tạo buổi học cấp kênh IVS riêng tư và phòng IVS Chat. Broadcast lấy endpoint/stream key từ IVS, playback trực tiếp dùng JWT ES384 hạn 10 phút, chat dùng token IVS Chat hạn phiên 180 phút. Replay vẫn là placeholder giai đoạn 2 và chưa đặt signed cookie CloudFront.

## Chạy local

Cần [uv](https://docs.astral.sh/uv/) và Docker.

```bash
docker run -d --rm --name syncstream-postgres \
  -e POSTGRES_USER=syncstream -e POSTGRES_PASSWORD=local \
  -e POSTGRES_DB=syncstream -p 127.0.0.1:5432:5432 postgres:17
cd backend
uv sync
export DATABASE_URL='postgresql+psycopg://syncstream:local@127.0.0.1:5432/syncstream?sslmode=disable'
export DEBUG_AUTH=1
# Chờ PostgreSQL sẵn sàng trước khi chạy migration.
uv run python -m app.db.migrate
uv run python -m app.db.seed
uv run uvicorn app.main:app --reload
```

- Tài liệu và thử API: http://127.0.0.1:8000/api/docs
- Spec: http://127.0.0.1:8000/api/openapi.json
- Dừng PostgreSQL local: `docker rm -f syncstream-postgres`.

Seed tùy chọn tạo lớp **Điện toán đám mây - Nhóm 1**, mã **K7Q2XM**, với giáo viên `00000000-0000-0000-0000-00000000000a` và học sinh `00000000-0000-0000-0000-00000000000b`. Chạy lại seed không sửa lớp mẫu đã có hoặc dữ liệu người dùng. Seed không tự chạy khi API khởi động.

| Buổi | Trạng thái |
|---|---|
| Tuần 9: Auto Scaling | ENDED, RECORDED, READY; có tóm tắt, chương và 8 đoạn bản ghi lời |
| Tuần 10: Giám sát với CloudWatch | ENDED, RECORDED, PROCESSING |
| Tuần 11: Kiến trúc serverless | SCHEDULED, NONE, NOT_STARTED |

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DATABASE_URL` | Không đặt | URL SQLAlchemy; ưu tiên hơn các biến `DB_*`. Local dùng `sslmode=disable` |
| `DB_HOST` | Bắt buộc khi thiếu URL | Địa chỉ PostgreSQL/RDS |
| `DB_PORT` | `5432` | Cổng PostgreSQL |
| `DB_NAME` | Bắt buộc khi thiếu URL | Tên database |
| `DB_USER` | Bắt buộc khi thiếu URL | Tài khoản database |
| `DB_PASSWORD` | Bắt buộc khi thiếu URL | Mật khẩu thô; bộ dựng URL tự mã hóa ký tự đặc biệt |
| `DB_SSLMODE` | `require` | TLS cho kết nối dựng từ `DB_*`; giữ `require` khi dùng RDS |
| `COGNITO_USER_POOL_ID` | Bắt buộc khi xác thực JWT hoặc cấp chat token | User pool phát hành token và tra tên người dùng |
| `COGNITO_CLIENT_ID` | Bắt buộc khi xác thực JWT | App client hợp lệ |
| `AWS_REGION_NAME` | `ap-south-1` | Vùng của IVS, IVS Chat, Secrets Manager và Cognito |
| `IVS_RECORDING_CONFIG_ARN` | Bắt buộc khi tạo buổi | Recording configuration gắn với kênh IVS |
| `IVS_CHAT_LOGGING_CONFIG_ARN` | Bắt buộc khi tạo buổi | Logging configuration gắn với phòng IVS Chat |
| `IVS_PLAYBACK_KEY_SECRET_ID` | Bắt buộc khi xem trực tiếp | Secrets Manager SecretString là PEM private key EC P-384; public key tương ứng phải đăng ký với IVS |
| `DEBUG_AUTH` | `0` | Chỉ đặt `1` khi phát triển hoặc kiểm thử |

`DATABASE_URL` cũng chấp nhận tiền tố `postgresql://` (tự dùng driver psycopg 3). Khi tự viết URL, cần URL-encode mật khẩu; khi dùng `DB_PASSWORD`, truyền nguyên văn.

Boto3 lấy credentials từ credential chain mặc định (task role khi chạy ECS); API không tạo hạ tầng IAM hay configuration. `DEBUG_AUTH` chỉ thay xác thực, không thay AWS bằng dữ liệu mẫu: chạy local cần các configuration trên nếu dùng chức năng IVS/chat. Client AWS tạo lười và dùng lại trong mỗi process. Khóa ký cache trong bộ nhớ đến khi process khởi động lại (cần restart khi đổi khóa); tên hiển thị cache tối đa 256 username trong 5 phút, ưu tiên thuộc tính `name`, rồi phần trước `@` của email, rồi `Người dùng`. Tên được tra bằng claim `username` của access token; token cũ thiếu claim này dùng `sub`.

Tạo buổi insert row trong transaction, cấp kênh `ss-{session_id}` và phòng cùng tên với tags `project`, `session_id`, `class_id`, rồi commit ARN. Lỗi cấp tài nguyên hoặc commit trả 502, rollback row và thu hồi tài nguyên đã tạo. Nếu AWS từ chối cả thao tác thu hồi sau retry của SDK, API ghi ARN cần xử lý vào log; không ghi stream key, chat token hay khóa ký. Endpoint broadcast/playback đọc metadata qua `ivs:GetChannel`; thiếu ARN trả 409. Quyền và biến môi trường do người triển khai cấp.

## Migration

```bash
uv run python -m app.db.migrate
# Tạo revision mới khi thay đổi schema:
uv run alembic revision --autogenerate -m 'mo ta thay doi'
```

Một initial revision tạo bảng, CHECK trạng thái, khóa ngoại và chỉ mục. `unaccent` cùng hàm `public.f_unaccent` hỗ trợ cột `tsv` sinh tự động và chỉ mục GIN. Tài khoản chạy migration cần quyền tạo bảng, hàm và extension `unaccent` (hoặc extension được cài sẵn). Downgrade giữ lại extension vì có thể được dùng chung.

`scripts/start.sh` chạy migration trước khi `exec uvicorn`; Docker dùng script này với user không phải root. Migration giữ `pg_advisory_lock` trên chính kết nối Alembic cho đến khi hoàn tất, tránh nhiều task Fargate cùng nâng cấp schema. Dùng `python -m app.db.migrate` khi triển khai; lệnh Alembic trực tiếp không lấy khóa này.

Tìm kiếm dùng `websearch_to_tsquery`, `simple` và `unaccent`, giới hạn 20 kết quả trong lớp và xếp theo `ts_rank`. `ts_headline` giữ văn bản gốc có dấu; truy vấn không dấu vẫn tìm được kết quả nhưng có thể không đánh dấu `<b>` trên từ có dấu. Cần xử lý HTML an toàn khi hiển thị snippet ở frontend.

## Xác thực

Mặc định, mọi endpoint `/api` yêu cầu `Authorization: Bearer <access-token>`. API kiểm tra chữ ký RS256 qua JWKS Cognito có cache, `iss`, `exp`, `token_use=access` và `client_id`. `sub` là chuỗi định danh; có nhóm `teacher` thì nhận vai trò giáo viên, còn lại là học sinh. ID token không hợp lệ cho API này. Thiếu token hoặc token sai trả 401 với `WWW-Authenticate: Bearer`.

Khi `DEBUG_AUTH=1`, header `X-Debug-Role: teacher` hoặc `student` chọn tài khoản mẫu; không gửi thì mặc định học sinh mẫu. Có thể thêm `X-Debug-User: <sub>` để giả lập người khác. Header mẫu được ưu tiên khi bật chế độ này và bị bỏ qua hoàn toàn khi tắt. OpenAPI giữ mô tả UUID của header mẫu để tương thích spec cũ; runtime chấp nhận sub dạng chuỗi.

Quyền trên lớp dựa vào bảng `enrollments`: người ngoài lớp nhận 404; thành viên không có quyền giáo viên nhận 403 khi gọi tác vụ giáo viên. `/healthz`, `/api/docs` và `/api/openapi.json` công khai.

## Cấu trúc

| File | Nội dung |
|---|---|
| `app/models.py` | Model Pydantic, hợp đồng request/response |
| `app/routers/` | 13 endpoint theo nhóm `classes`, `sessions` |
| `app/auth.py` | Access token Cognito và chế độ debug |
| `app/aws.py` | Gateway AWS có dependency override, client tạo lười, cache tên và khóa ký |
| `app/deps.py` | Kiểm tra quyền trên lớp và buổi (FR-02) |
| `app/db/models.py` | Typed ORM, tách biệt model API |
| `app/db/config.py`, `app/db/session.py` | URL, engine và dependency session theo request |
| `app/db/repo.py` | Truy vấn, ghi danh, lưu buổi học và tìm kiếm |
| `app/db/migrate.py`, `alembic/` | Migration có khóa khi khởi động |
| `app/db/seed.py` | Dữ liệu mẫu tùy chọn, idempotent |
| `openapi.json` | Spec đã sinh để Frontend dùng |

## Cập nhật spec sau khi sửa model

```bash
uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))" > openapi.json
```

Giữ nguyên đường dẫn, request và response. Spec hiện giữ phần mô tả giai đoạn khung để không đổi hợp đồng; trạng thái triển khai thực tế được mô tả trong README này.

## Test

```bash
uv run pytest -q
```

Fixture tự chạy `postgres:17` trên cổng host ngẫu nhiên, chờ sẵn sàng, chạy migration, truncate và seed trước mỗi test API/database rồi xóa container khi xong. Không dùng database phát triển. Nếu Docker không truy cập được, các test cần PostgreSQL được đánh dấu skip. Test route override `app.aws.get_aws` bằng gateway giả có ghi nhận lời gọi; test gateway dùng client giả kiểm tra tên/tags/tham số AWS và cache. Test JWT dùng khóa RSA/P-384 local; mọi test chặn tạo boto3 client thật, không gọi mạng hay AWS.
