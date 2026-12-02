# 4. Chạy và hiểu backend local

[Mục lục](../chay-local-windows.md) | [Trước: WSL và Docker](03-wsl-va-docker.md) | [Tiếp: Frontend](05-frontend.md)

## 4.1. Backend làm gì?

Backend nằm trong `backend/`, dùng FastAPI, SQLAlchemy và PostgreSQL. Nó xử lý request, xác thực, quyền trong lớp, dữ liệu nghiệp vụ và các lời gọi AWS cần thiết.

Uvicorn là server chạy ứng dụng FastAPI. PostgreSQL là một tiến trình khác, trong hướng dẫn này chạy bằng Docker. Dừng Uvicorn không đồng thời dừng PostgreSQL; khởi động Uvicorn cũng không tự tạo database.

Đọc cùng [README backend](../../backend/README.md). Khi mô tả cũ và code hiện tại không khớp, kiểm tra router, model và OpenAPI đang chạy thay vì đoán hành vi.

## 4.2. Điều kiện trước khi bắt đầu

- Đã clone đúng repo và mở PowerShell.
- uv hoạt động.
- Docker Engine chạy và PostgreSQL báo `accepting connections` theo [chương 3](03-wsl-va-docker.md).
- Biết container đang dùng host port nào.
- Chưa dùng URL database môi trường nhóm để làm theo các bước seed local.

Trong terminal backend:

```powershell
Set-Location 'D:\CloudComputing\syncstream\backend'
Get-Location
Get-ChildItem pyproject.toml,uv.lock,.python-version
```

Nếu không thấy các file trên, sửa thư mục trước khi cài dependencies.

## 4.3. Cài môi trường theo lockfile

```powershell
uv sync --locked
uv run python --version
```

Chạy từng dòng. `uv sync --locked` dùng khai báo và lockfile của repo; nếu hai file không khớp, lệnh sẽ yêu cầu xử lý thay vì tự cập nhật lockfile.

Các nhóm thư viện chính:

| Nhóm | Vai trò |
| --- | --- |
| FastAPI, Pydantic | Router, validation và dữ liệu request/response. |
| Uvicorn | Chạy server HTTP. |
| SQLAlchemy, psycopg | ORM, kết nối PostgreSQL. |
| Alembic | Phiên bản schema database. |
| PyJWT, cryptography | Kiểm tra/ký token theo phần được triển khai. |
| boto3 | Gọi AWS theo cấu hình và quyền của môi trường. |
| pytest, httpx | Kiểm thử backend. |

Không cần kích hoạt môi trường bằng script PowerShell khi dùng `uv run`. Cũng không cần cài lại mọi thư viện vào Python toàn máy.

## 4.4. Đặt biến môi trường cho database local

Vẫn trong terminal backend:

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://syncstream:local@127.0.0.1:5432/syncstream?sslmode=disable'
$env:DEBUG_AUTH = '1'
```

Ý nghĩa URL:

| Phần | Ý nghĩa |
| --- | --- |
| `postgresql+psycopg` | SQLAlchemy dùng driver psycopg. |
| `syncstream:local` | User và mật khẩu ví dụ của database local. |
| `127.0.0.1:5432` | PostgreSQL công bố trên máy Windows. |
| `/syncstream` | Tên database. |
| `sslmode=disable` | Ví dụ cho kết nối local; không áp dụng thay cấu hình TLS của RDS. |

Nếu chọn host port 5433 ở Docker, sửa URL thành cổng đó. Lệnh backend chạy trên Windows nên dùng port host; không nhầm với cổng bên trong container.

Theo `app/db/config.py`, `DATABASE_URL` được ưu tiên hơn các biến `DB_*`. Khi có URL cũ trong terminal, sửa `DB_HOST` chưa chắc thay đổi đích kết nối. Không in URL thật có mật khẩu lên báo cáo hoặc ảnh chụp.

Các biến đặt bằng `$env:` chỉ tồn tại trong phiên và tiến trình con. Terminal mới cần đặt lại. Không cấu hình debug vĩnh viễn trên toàn hệ thống để khỏi gõ lại.

## 4.5. Migration: tạo hoặc nâng cấp schema

```powershell
uv run python -m app.db.migrate
```

Migration quản lý cấu trúc bảng, ràng buộc, chỉ mục và các thay đổi schema theo phiên bản. Đây không phải lệnh nạp lớp mẫu.

Repo cung cấp entrypoint này để lấy khóa migration trên kết nối PostgreSQL trước khi Alembic nâng cấp. Ưu tiên nó thay vì chạy lệnh Alembic trực tiếp bỏ qua cơ chế khóa của project.

Chỉ chạy seed khi migration thành công. Nếu có traceback, xem lỗi cuối cùng và terminal đúng `DATABASE_URL`; đừng chạy tiếp để tạo thêm lỗi thứ cấp.

Khi cần đổi schema trong một công việc phát triển, [AGENTS.md mục 7](../../AGENTS.md) yêu cầu thêm migration mới, không sửa migration đã có. Chạy dự án không yêu cầu tự tạo revision mới.

## 4.6. Seed: nạp dữ liệu mẫu

```powershell
uv run python -m app.db.seed
```

Dữ liệu seed gồm:

| Dữ liệu | Giá trị hoặc ý nghĩa |
| --- | --- |
| Lớp | Điện toán đám mây - Nhóm 1 |
| Mã lớp | `K7Q2XM` |
| Giáo viên mẫu | `00000000-0000-0000-0000-00000000000a` |
| Học sinh mẫu | `00000000-0000-0000-0000-00000000000b` |
| Buổi READY | Có summary, chương và transcript mẫu. |
| Buổi PROCESSING | Dùng để quan sát trạng thái chưa hoàn tất. |
| Buổi SCHEDULED | Chưa bắt đầu. |

Seed hiện kiểm tra lớp mẫu đã tồn tại và không ghi đè nó. Vì vậy chạy lại không phải cách đặt lại toàn bộ dữ liệu hoặc sửa các chỉnh sửa đã làm trên lớp seed.

Các ARN/đường dẫn bản ghi trong seed có thể là giá trị giả phục vụ phát triển. Có metadata READY không bảo đảm video tồn tại thật trên AWS. Đọc transcript local và phát video là hai phép kiểm tra khác nhau.

## 4.7. Khởi động API

```powershell
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Giữ terminal mở. Khi thấy startup complete và địa chỉ server, mở terminal kiểm tra khác:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/healthz'
Invoke-RestMethod 'http://127.0.0.1:8000/api/classes' -Headers @{ 'X-Debug-Role' = 'teacher' }
```

Health hiện không truy vấn database; `ok=True` chỉ xác nhận handler health phản hồi. Request danh sách lớp kiểm tra thêm đường kết nối database và tài khoản debug.

Địa chỉ hữu ích:

- [Health](http://127.0.0.1:8000/healthz)
- [Swagger UI](http://127.0.0.1:8000/api/docs)
- [OpenAPI JSON](http://127.0.0.1:8000/api/openapi.json)

Để phát triển và tự tải lại sau sửa code, có thể dùng:

```powershell
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Dừng server cũ bằng `Ctrl+C` trước khi chạy lệnh mới cùng cổng. `--reload` phục vụ phát triển; không phải bước deploy.

## 4.8. Xác thực debug và giới hạn

Với `DEBUG_AUTH=1`, backend nhận header `X-Debug-Role: teacher` hoặc `student`. Thiếu header thì mặc định học sinh mẫu. `X-Debug-User` có thể chỉ định định danh thử khác, nhưng người đó không tự có quyền trong lớp.

Debug chỉ đổi cách xác định người dùng; các kiểm tra quyền enrollment vẫn có tác dụng. Nó không tạo tài khoản Cognito, không bypass đăng nhập frontend và không thay AWS bằng fake gateway.

Chỉ mở server debug trên `127.0.0.1` trong lộ trình này. Khi chuyển sang xác thực thật, cần cấu hình Cognito và access token hợp lệ, đồng thời tắt debug. Đó là bài tích hợp riêng, không phải đổi một header trong UI.

## 4.9. Endpoint nào có thể cần AWS?

- Tạo lớp và liệt kê lớp chủ yếu thao tác database.
- Tạo buổi có thể cấp kênh IVS và phòng IVS Chat.
- Broadcast có thể lấy endpoint và stream key.
- Playback có thể cần khóa ký token hoặc signed cookie.
- Chat token phụ thuộc phòng chat và thông tin tên người dùng.
- Ask/search AI có thể gọi dịch vụ AI khi xử lý nội dung phù hợp.
- URL tải lên/tải xuống tài liệu có thể được ký cho S3.

Không dùng POST tạo buổi, lấy khóa phát hoặc gọi AI làm health check database. Thử các endpoint database/read-only trước, rồi mới thực hiện bài thử AWS theo quyền và quy tắc dự án.

## 4.10. Đọc log và cấu trúc source

| File/thư mục | Cần đọc khi nào? |
| --- | --- |
| `app/main.py` | Đường dẫn docs, đăng ký router và middleware. |
| `app/auth.py` | Access token, tài khoản debug và role. |
| `app/deps.py` | Kiểm tra quyền trong lớp/buổi. |
| `app/routers/` | Endpoint và xử lý request. |
| `app/models.py` | Model request/response công khai. |
| `app/db/config.py` | Cách dựng URL database. |
| `app/db/models.py`, `repo.py` | ORM và truy vấn. |
| `app/db/migrate.py`, `alembic/` | Quản lý schema. |
| `app/aws.py` | Gateway AWS. |

Khi lỗi, ghi lại endpoint, status code, thời điểm và dòng cuối traceback. Không gửi request body, token hoặc stream key nếu không cần cho chẩn đoán. Không sửa ngay model API hoặc schema chỉ vì một request ví dụ bị 422.

## 4.11. Kiểm thử backend

Trong terminal riêng tại `backend/`, với Docker hoạt động:

```powershell
uv run pytest -q
```

Fixture tạo database/container kiểm thử riêng theo code test; không dùng kết quả này để suy ra database phát triển đã được seed. Test có gateway giả và chặn tạo AWS client thật theo fixture.

Đọc đủ kết quả `passed`, `failed`, `skipped`, `errors`. Nếu Docker không truy cập được, một số test có thể skip. Báo số thực tế; không gọi đó là toàn bộ test đạt nếu còn skip chưa đánh giá.

Chương này không yêu cầu viết hay sửa test khi chỉ làm theo hướng dẫn chạy local. Khi sửa code thật, dùng phép kiểm tra tương ứng với thay đổi và quy tắc repo.

## 4.12. Dừng và chạy lại

Dừng Uvicorn bằng `Ctrl+C`. Nếu không dùng database nữa, xem lệnh dừng ở [chương Docker](03-wsl-va-docker.md).

Phiên sau: mở Docker Desktop → bật container → chờ ready → mở terminal backend → đặt lại biến → chạy migration nếu code có migration mới → chạy server. Không cần seed lại chỉ vì vừa restart Windows.

Khi gặp lỗi, dùng [chương xử lý lỗi](08-xu-ly-loi-va-quy-trinh-hang-ngay.md); khi cần thử request cụ thể, đọc [chương API](06-api.md).
