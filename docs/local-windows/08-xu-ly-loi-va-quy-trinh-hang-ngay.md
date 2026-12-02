# 8. Xử lý lỗi và quy trình hằng ngày

[Mục lục](../chay-local-windows.md) | [Trước: Quy tắc cho agent](07-quy-tac-cho-agent.md)

## 8.1. Cách dùng chương này

Đây là phần để mở lại sau khi đã cài môi trường lần đầu. Nếu chưa cài Node, uv, WSL hoặc Docker, quay về [chuẩn bị công cụ](02-chuan-bi-cong-cu.md) và [Docker](03-wsl-va-docker.md).

Nguyên tắc chẩn đoán: kiểm tra từ tầng thấp lên cao, thay một yếu tố mỗi lần và giữ lại thông tin lỗi trước khi thử cách khác. Không xóa môi trường hoặc cập nhật tất cả dependencies như bước đầu tiên.

## 8.2. Bắt đầu phiên chỉ xem giao diện

Không cần bật Docker nếu chỉ dùng mock:

```powershell
Set-Location 'D:\CloudComputing\syncstream\frontend'
$env:VITE_MOCK = '1'
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Nếu chưa có dependencies hoặc vừa cập nhật lockfile, dừng server rồi chạy `npm.cmd ci` trước. Nếu đã có phiên Vite, dùng đúng phiên đó thay vì mở thêm nhiều server.

Mở URL được in trên terminal. Xác nhận role mock và trang đang thử. Khi xong, `Ctrl+C` trong terminal frontend.

## 8.3. Bắt đầu phiên backend local

Mở Docker Desktop, chờ Engine sẵn sàng. Các lệnh dưới giả định container đã được tạo theo chương Docker:

```powershell
docker version
docker start syncstream-postgres
docker exec syncstream-postgres pg_isready -U syncstream -d syncstream
```

Chỉ tiếp tục sau khi database ready. Trong terminal backend:

```powershell
Set-Location 'D:\CloudComputing\syncstream\backend'
$env:DATABASE_URL = 'postgresql+psycopg://syncstream:local@127.0.0.1:5432/syncstream?sslmode=disable'
$env:DEBUG_AUTH = '1'
uv run python -m app.db.migrate
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Chạy từng lệnh và chỉ chuyển bước khi thành công. Không cần seed lại mỗi lần; seed không phải công cụ reset dữ liệu. Nếu code/dependencies vừa đổi, đồng bộ bằng `uv sync --locked` trước khi chạy theo [chương backend](04-backend.md).

Mở terminal kiểm tra:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/healthz'
Invoke-RestMethod 'http://127.0.0.1:8000/api/classes' -Headers @{ 'X-Debug-Role' = 'teacher' }
```

Health kiểm tra handler; request lớp kiểm tra thêm xác thực debug/database. Cần cả hai để có bức tranh rõ hơn.

## 8.4. Bắt đầu phiên frontend thật

Đọc [cấu hình frontend](05-frontend.md) để chọn đúng Cognito và proxy. Khi đã cấu hình `.env.local` cho backend mong muốn:

```powershell
Set-Location 'D:\CloudComputing\syncstream\frontend'
$env:VITE_MOCK = '0'
Remove-Item Env:VITE_DEV_API_PROXY -ErrorAction SilentlyContinue
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Tự đăng nhập trong giao diện bằng tài khoản đúng user pool. Không gửi mật khẩu lên chat để nhờ người khác nhập. Nếu backend debug local, nhớ giới hạn role/enrollment được giải thích ở chương frontend.

Không mặc định bật frontend thật là đã chọn backend local: phải kiểm tra proxy. Ngược lại, một backend local đang chạy không ngăn frontend gọi môi trường nhóm nếu proxy vẫn trỏ ra đó.

## 8.5. Kết thúc phiên

1. Dừng frontend bằng `Ctrl+C` tại đúng terminal.
2. Dừng backend bằng `Ctrl+C` tại đúng terminal.
3. Nếu không cần PostgreSQL nữa, dừng container:

```powershell
docker stop syncstream-postgres
docker ps -a --filter name=syncstream-postgres
```

4. Xem `git status` để biết file thay đổi.
5. Nếu phiên có AWS thật, thực hiện bàn giao/dọn dẹp/tắt theo [AGENTS.md](../../AGENTS.md), không suy đoán trạng thái tài nguyên.

Dừng container không xóa dữ liệu. Đóng trình duyệt cũng không dừng server. Sleep máy không phải quy trình cleanup AWS.

## 8.6. Sơ đồ chẩn đoán từ thấp lên cao

```text
Lệnh không chạy
  -> công cụ / PATH / shell / thư mục
Docker không phản hồi
  -> Desktop / Engine / WSL / ảo hóa / reboot
PostgreSQL không sẵn sàng
  -> trạng thái container / logs / user / database / port
Backend không chạy
  -> Python / dependencies / biến môi trường / migration
API lỗi
  -> URL / auth / quyền / validation / trạng thái / AWS
Frontend lỗi
  -> dependency / config / mock / proxy / Console / Network
Video hoặc AI lỗi riêng
  -> phụ thuộc riêng của endpoint, không chỉ database
```

Nếu một tầng chưa đạt, xử lý tầng đó trước. Ví dụ PostgreSQL chưa ready thì chưa cần sửa component danh sách lớp.

## 8.7. Công cụ hoặc lệnh không được nhận

```powershell
Get-Location
Get-Command git,node,npm.cmd,uv,docker -ErrorAction SilentlyContinue |
    Select-Object Name,Source
```

Kiểm tra tên lệnh, shell, thư mục và terminal cũ. Mở lại terminal hoặc VS Code sau cài đặt. Không sao chép một đường dẫn runtime riêng của máy người khác vào hướng dẫn chung.

Nếu lỗi là `npm.ps1 cannot be loaded`, thử `npm.cmd`. Nếu lỗi là `VITE_MOCK` không phải lệnh, sửa cú pháp thành `$env:VITE_MOCK = '1'`. Hai lỗi này không yêu cầu sửa React.

## 8.8. Cổng bị chiếm

```powershell
Get-NetTCPConnection -State Listen -LocalPort 5432,8000,5173 -ErrorAction SilentlyContinue |
    Select-Object LocalAddress,LocalPort,OwningProcess
```

Lấy PID cần xem từ cột `OwningProcess`, ví dụ thay số 12345 bằng PID thực tế:

```powershell
Get-Process -Id 12345
```

Không dùng biến `$PID` làm biến tạm vì PowerShell dùng sẵn nó cho tiến trình hiện tại. Không dừng tất cả Node/Python để xử lý một cổng khi máy còn project khác.

Nếu đúng server cũ của bạn, ưu tiên quay về terminal đó và `Ctrl+C`. Nếu chọn cổng khác, ghi lại mọi URL cần cập nhật:

| Đổi cổng | Nơi cần cập nhật |
| --- | --- |
| PostgreSQL host port | `DATABASE_URL` của backend. |
| Backend HTTP port | `VITE_DEV_API_PROXY`, URL PowerShell/Swagger. |
| Frontend port | URL trình duyệt và bài thử proxy. |

Server cũ có thể vẫn giữ biến môi trường cũ. Refresh trang không thay thế việc khởi động lại đúng server.

## 8.9. Docker và database

```powershell
docker version
docker ps -a --filter name=syncstream-postgres
docker logs --tail 40 syncstream-postgres
docker exec syncstream-postgres pg_isready -U syncstream -d syncstream
```

Đọc theo thứ tự: Engine có phản hồi không, container có tồn tại/chạy không, log nói gì, database có nhận kết nối không.

Nếu container không tồn tại, quay lại bước tạo lần đầu. Nếu đã tồn tại nhưng dừng, dùng start. Nếu database báo sai mật khẩu, đối chiếu cấu hình đã dùng khi khởi tạo vùng dữ liệu; không xóa volume để bỏ qua lỗi.

Nếu có dữ liệu quan trọng, backup và kiểm tra cách khôi phục là công việc riêng. Không chạy lệnh prune hoặc xóa hàng loạt khi mục tiêu chỉ là khởi động lại.

## 8.10. Backend có lỗi nhưng health vẫn xanh

Health hiện trả `{ok: true}` mà không kiểm tra database. Vì vậy health xanh nhưng danh sách lớp lỗi có thể do kết nối, schema hoặc quyền.

Ghi lại:

- Endpoint và method.
- Status code.
- Dòng cuối traceback trong terminal backend.
- Có đổi code/config hay restart trước khi lỗi xuất hiện không.
- Database và xác thực đang dùng.

Không in `DATABASE_URL` có mật khẩu thật lên chat. Khi cần kiểm tra config, mô tả host local/port/database và tên biến, bỏ phần bí mật.

## 8.11. Đăng nhập, dữ liệu và quyền không khớp

| Hiện tượng | Điều cần xác định |
| --- | --- |
| Login không hoạt động | Cấu hình Cognito đúng và tài khoản đúng pool chưa? |
| Login được nhưng không có lớp | API trỏ đâu, user có enrollment ở DB đó không? |
| Giáo viên trên UI nhưng API trả quyền học sinh | Backend có bật debug mặc định học sinh không? |
| Tạo dữ liệu rồi reload bị mất | Có đang dùng fixture mock trong bộ nhớ không? |
| Mã lớp mock không tham gia được | Backend local dùng mã seed khác. |
| READY có chữ nhưng không có video | Seed có metadata, media/cookie/AWS chưa chắc có. |

Một lỗi quyền cần được phân tích theo hai cấp: danh tính/vai trò người dùng và quyền trong lớp. Không sửa model hoặc bỏ điều kiện backend chỉ để UI hết thông báo.

## 8.12. Cập nhật repo có kiểm soát

Trước khi lấy code:

```powershell
Set-Location 'D:\CloudComputing\syncstream'
git status --short --branch
git diff --stat
git branch --show-current
```

Nếu có việc đang làm, giữ lại và xử lý theo nhánh hiện tại. Không chuyển nhánh hoặc pull mù khi chưa biết file nào sẽ bị ảnh hưởng.

Tải thông tin remote không đồng thời cập nhật source local:

```powershell
git fetch origin
git log --oneline --max-count=5 origin/main
```

Khi đang ở `main`, working tree sạch và muốn cập nhật theo remote, có thể dùng:

```powershell
git merge --ff-only origin/main
```

Lệnh này không tự giải quyết một lịch sử đã phân kỳ. Nếu báo không fast-forward được, dừng và xem nhánh/lịch sử thay vì reset hoặc force để làm mất commit.

Nếu đang trên nhánh công việc, cập nhật base theo cách nhóm thống nhất. Bộ hướng dẫn không tự quyết định merge/rebase hoặc push thay người đọc.

Sau cập nhật:

1. Đọc phần thay đổi liên quan.
2. Dừng server trước khi đồng bộ dependencies.
3. Frontend: `npm.cmd ci` nếu manifest/lockfile hoặc môi trường cài cần đồng bộ.
4. Backend: `uv sync --locked` khi cần đồng bộ môi trường.
5. Chạy migration trên đúng database local nếu có migration mới.
6. Khởi động lại và kiểm tra health, dữ liệu, giao diện theo mục tiêu.

Không thực thi lại mọi script trong `scripts/` để cập nhật. Một số script là thực nghiệm, tải hoặc thao tác AWS thật.

## 8.13. Mẫu báo lỗi đầy đủ

```text
Mục tiêu đang làm:
Nhánh và commit:
Windows / PowerShell:
Node / npm / uv / Python nếu liên quan:
Docker có Client và Server không:
Frontend: mock hay thật, URL:
Backend: local hay AWS, URL:
Database: local hay môi trường nhóm:
Auth: debug hay Cognito:
Các bước tái hiện ngắn:
Kết quả mong đợi:
Kết quả thực tế:
Status code và lỗi đã che dữ liệu riêng:
Thay đổi gần nhất trước khi lỗi:
```

Chụp hoặc sao chép phần lỗi có ý nghĩa, không gửi toàn bộ bộ nhớ trình duyệt, token, cookie hoặc file môi trường. Nêu rõ điều đã thử để người hỗ trợ không lặp lại các bước không cần thiết.

## 8.14. Khi nào nên dừng và nhờ nhóm hỗ trợ?

- Máy cần quyền quản trị hoặc thay đổi BIOS ngoài khả năng của bạn.
- Không rõ database/URL đang trỏ vào local hay môi trường chung.
- Có nguy cơ xóa dữ liệu, volume hoặc commit chưa lưu.
- Thao tác cần secret, stream key hoặc quyền AWS chưa được cấp.
- Muốn thay hợp đồng API/schema hoặc tài liệu thiết kế do Lead quản lý.
- Test thực sự trượt và chưa hiểu nguyên nhân.

Mục tiêu là chạy đúng môi trường và có bằng chứng rõ. Không cần làm mọi phép kiểm tra cùng lúc; chọn phép kiểm tra giải quyết câu hỏi đang còn chưa rõ.
