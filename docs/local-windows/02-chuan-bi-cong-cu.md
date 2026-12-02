# 2. Chuẩn bị công cụ

[Mục lục](../chay-local-windows.md) | [Trước: Chọn phần cần chạy](01-chon-phan-can-chay.md) | [Tiếp: WSL và Docker](03-wsl-va-docker.md)

## 2.1. Danh sách theo nhu cầu

| Công cụ | Công dụng | Cần cho |
| --- | --- | --- |
| Git | Clone, quản lý nhánh và thay đổi | Làm việc với repo. |
| VS Code hoặc editor | Đọc, chỉnh file và mở terminal | Phát triển, viết tài liệu. |
| Node.js và npm | Cài dependencies, chạy Vite | Frontend. |
| uv | Quản lý Python và môi trường ảo | Backend. |
| Python 3.12 | Chạy API | Backend. |
| Docker Desktop và WSL 2 | Chạy Linux container PostgreSQL | Database, các test có Docker. |

`frontend/package.json` yêu cầu Node.js từ **22.12.0** trở lên. `backend/.python-version` chọn Python **3.12**. Khi repo thay đổi, kiểm tra lại các file khai báo thay vì dựa vào phiên bản từng dùng trên máy khác.

## 2.2. Mở đúng thư mục và terminal

Trong VS Code, mở thư mục `syncstream`, chọn **Terminal → New Terminal**, rồi dùng profile PowerShell.

```powershell
Get-Location
Get-ChildItem
```

Gốc repo có `frontend`, `backend`, `docs`, `infra`, `README.md` và `AGENTS.md`. Nếu đang ở `frontend`, lệnh `uv sync` sẽ không tự chuyển sang backend. Nếu đang ở gốc, `npm.cmd ci` không tự tìm `frontend/package.json`.

Ví dụ chuyển về gốc:

```powershell
Set-Location 'D:\CloudComputing\syncstream'
```

Thay đường dẫn trên nếu clone nơi khác. Không cần tạo ổ D hoặc sao chép repo chỉ để giống ví dụ.

Các shell có cú pháp khác nhau. PowerShell dùng `$env:TEN_BIEN = 'gia-tri'`; không dùng `export` hoặc cú pháp đặt biến trước lệnh của shell Unix.

## 2.3. Cài Git và clone

Cài từ [Git for Windows](https://git-scm.com/downloads/win), mở terminal mới rồi kiểm tra:

```powershell
git --version
```

Trong thư mục muốn lưu repo:

```powershell
git clone https://github.com/hdungz/syncstream.git
Set-Location '.\syncstream'
git status --short --branch
git remote -v
```

Nếu đã có bản clone, mở bản đó. Không clone bên trong thư mục `syncstream` chỉ để cập nhật; dễ tạo thư mục lồng nhau và sửa nhầm checkout.

`git status` cho biết nhánh và file thay đổi. `git remote -v` giúp xác nhận repo đích. Trước khi sửa hoặc commit, xem cả hai thay vì suy đoán từ tên thư mục.

### Danh tính commit

```powershell
git config --get user.name
git config --get user.email
```

Tên/email cần thuộc chính người đóng góp. Không dùng danh tính thành viên khác để bỏ qua lỗi cấu hình Git. Quy ước mã việc, commit và PR ở [CONTRIBUTING.md](../../CONTRIBUTING.md).

## 2.4. Node.js và npm

Cài Node.js đáp ứng yêu cầu project từ [trang chính thức](https://nodejs.org/en/download). npm thường đi kèm bộ cài phát triển Node.js.

```powershell
node --version
npm.cmd --version
Get-Command node,npm.cmd
```

Có `node.exe` nhưng không có npm có thể là môi trường chỉ cung cấp runtime. Cần công cụ phát triển có npm để dùng các lệnh trong bộ hướng dẫn này.

Trên Windows, dùng `npm.cmd` để tránh trường hợp PowerShell chặn `npm.ps1`. Đây vẫn là npm; không cần đổi package manager hay nới Execution Policy chỉ để chạy project.

### Hiểu `npm ci`

`npm.cmd ci` cài theo `package-lock.json`, phù hợp khi tải repo hoặc đồng bộ dependencies. Nó xây dựng lại `node_modules`, nên dừng server trước khi cài lại.

Repo có lockfile npm. Không tự tạo thêm lockfile yarn/pnpm hoặc cập nhật toàn bộ package khi chỉ định chạy thử. Nếu cài đặt làm thay đổi file ngoài dự kiến, kiểm tra `git status` và nguyên nhân trước khi commit.

Nếu `npm ci` báo package manifest không khớp lockfile, đọc lỗi và đối chiếu checkout. Không xóa lockfile chỉ để bỏ qua kiểm tra.

## 2.5. uv và Python 3.12

Theo [hướng dẫn uv](https://docs.astral.sh/uv/getting-started/installation/), có thể cài bằng WinGet:

```powershell
winget install --id astral-sh.uv --exact --source winget
```

Mở terminal mới:

```powershell
uv --version
Set-Location 'D:\CloudComputing\syncstream\backend'
uv sync --locked
uv run python --version
```

uv dùng Python được project chọn và có thể tải bản phù hợp nếu chưa có, tùy cấu hình và quyền mạng. Lần cài đầu cần kết nối mạng. Môi trường riêng nằm ở `backend/.venv`.

Ưu tiên `uv run python` khi làm trong backend để tránh dùng nhầm Python hệ thống. Không cần tự kích hoạt `.venv` cho các lệnh `uv run` được ghi trong hướng dẫn.

Không commit `.venv`, không sao chép nó giữa máy và không cài package thủ công vào Python toàn hệ thống để chữa lỗi project. Nếu cần thêm dependency, đó là thay đổi khai báo/lockfile cần review riêng.

## 2.6. PATH và terminal cũ

PATH là nơi Windows tìm executable khi gõ tên lệnh. Trình cài có thể cập nhật PATH nhưng tiến trình terminal hoặc VS Code đang mở vẫn giữ giá trị cũ.

Thứ tự kiểm tra khi lệnh không được nhận:

1. Xác nhận cài đặt đã hoàn tất.
2. Mở terminal mới.
3. Nếu terminal tích hợp chưa nhận, mở lại VS Code.
4. Dùng `Get-Command` để biết lệnh đang trỏ tới executable nào.
5. Chỉ sau đó mới kiểm tra vị trí cài theo phần mềm.

```powershell
Get-Command git,node,npm.cmd,uv,docker -ErrorAction SilentlyContinue |
    Select-Object Name,Source
```

Không xuất hiện trong kết quả chưa đủ để kết luận chưa cài. Có thể do PATH, tài khoản cài theo người dùng hoặc tiến trình editor cũ.

## 2.7. Biến môi trường theo phiên

```powershell
$env:VITE_MOCK = '1'
Write-Output $env:VITE_MOCK
```

Giá trị này áp dụng cho terminal hiện tại và tiến trình con mở từ đó. Terminal khác không tự nhận. Khi server đã chạy, đặt lại biến ở shell không tự đổi môi trường của server đó; dừng và khởi động server lại.

File môi trường cũng có quy tắc riêng. Vite đọc các file cấu hình frontend, còn backend trong bộ tài liệu này dùng `$env:DATABASE_URL` rõ ràng. Đừng giả định tạo một file `.env` ở thư mục bất kỳ sẽ cấu hình được mọi tiến trình.

Không ghi mật khẩu hoặc token thật vào tài liệu, ảnh chụp terminal hay commit. Chương [quy tắc cho agent](07-quy-tac-cho-agent.md) giải thích thêm cách giữ phạm vi thay đổi.

## 2.8. Chia terminal để dễ theo dõi

| Terminal | Thư mục | Nội dung |
| --- | --- | --- |
| Frontend | `frontend/` | Vite, lỗi TypeScript và giao diện. |
| Backend | `backend/` | Biến môi trường, Uvicorn và traceback API. |
| Kiểm tra | Gốc repo | Docker, request PowerShell và Git. |

Đặt tên terminal nếu editor hỗ trợ. Terminal server thường đang bận giữ tiến trình; mở terminal khác để gõ request thay vì dừng server.

Không cần quyền quản trị cho mọi thao tác phát triển. Cài đặt hoặc bật tính năng Windows có thể yêu cầu quyền đó; việc chạy Vite và sửa Markdown thông thường không yêu cầu.

## 2.9. Điều kiện hoàn thành

- Xác định đúng gốc repo và remote.
- Có Node/npm nếu chọn frontend.
- Có uv, Python project phù hợp nếu chọn backend.
- Biết cách mở PowerShell, chuyển thư mục và xem PATH.
- Biết biến môi trường thuộc terminal nào.
- Đọc [WSL và Docker](03-wsl-va-docker.md) nếu cần database, hoặc chuyển sang [frontend mock](05-frontend.md) nếu chỉ xem giao diện.
