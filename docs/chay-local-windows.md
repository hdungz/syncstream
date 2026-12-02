# Hướng dẫn SyncStream trên Windows

Bộ tài liệu dành cho người mới, sử dụng PowerShell trên Windows hoặc terminal PowerShell trong VS Code. Chọn một lộ trình rồi thực hiện từng bước; không cần cài mọi công cụ nếu chỉ muốn xem giao diện.

## Các chương

| Chương | Nội dung |
| --- | --- |
| [1. Chọn phần cần chạy](local-windows/01-chon-phan-can-chay.md) | Frontend, backend, database, mock, seed, AWS và lộ trình theo mục tiêu. |
| [2. Chuẩn bị công cụ](local-windows/02-chuan-bi-cong-cu.md) | Git, VS Code, PowerShell, Node.js, npm, uv, Python, PATH và môi trường. |
| [3. WSL và Docker](local-windows/03-wsl-va-docker.md) | Cài đặt, kiểm tra Engine, PostgreSQL, lưu dữ liệu và lỗi ảo hóa Windows. |
| [4. Backend](local-windows/04-backend.md) | Dependencies, cấu hình, migration, seed, chạy API, log và kiểm thử. |
| [5. Frontend](local-windows/05-frontend.md) | Mock, chế độ thật, Cognito, proxy, màn hình, chỉnh giao diện và kiểm thử. |
| [6. API](local-windows/06-api.md) | HTTP, JSON, Swagger, request PowerShell, quyền và đọc lỗi. |
| [7. Quy tắc cho agent](local-windows/07-quy-tac-cho-agent.md) | Áp dụng AGENTS.md, giao việc, Git, bí mật, AWS, xác minh và bàn giao. |
| [8. Xử lý lỗi và quy trình hằng ngày](local-windows/08-xu-ly-loi-va-quy-trinh-hang-ngay.md) | Bật/tắt môi trường, chẩn đoán theo tầng, cập nhật repo và thu thập thông tin. |

## Lộ trình đọc

- **Xem hoặc chỉnh giao diện:** chương 1 → phần Git/Node/npm ở chương 2 → mock ở chương 5.
- **Học API và database:** chương 2 → chương 3 → chương 4 → chương 6.
- **Dùng tài khoản thật:** đọc chương 1 và phần Cognito/proxy ở chương 5 trước khi khởi động; xác định backend đang ở máy hay trên AWS.
- **Làm việc với agent:** chương 7, đồng thời đọc quy tắc gốc của repo.
- **Đã chạy lần đầu và muốn chạy lại:** chương 8.

## Quy ước

1. Các ví dụ dùng gốc repo `D:\CloudComputing\syncstream`. Thay bằng đường dẫn thực tế của bạn.
2. Đoạn `powershell` là lệnh. Đoạn `dotenv`, `json`, `text` là cấu hình hoặc kết quả minh họa.
3. Chạy từng lệnh và chỉ tiếp tục khi bước trước thành công. Không dán toàn bộ tài liệu vào terminal.
4. Giá trị trong dấu `<...>` phải được thay trước khi dùng.
5. `$env:...` áp dụng cho terminal hiện tại và tiến trình con, không tự đồng bộ sang terminal khác.
6. Giữ frontend và backend trong các terminal riêng khi cần dùng chúng.

## Phạm vi

Frontend mock, database seed local và dữ liệu AWS thật là ba nguồn khác nhau. Chúng không tự đồng bộ. Mở được giao diện hoặc health check không chứng minh livestream, chat, bản ghi và AI hoạt động.

Đây là tài liệu vận hành bổ sung, không thay thế [README frontend](../frontend/README.md), [README backend](../backend/README.md), [AGENTS.md](../AGENTS.md) và [CONTRIBUTING.md](../CONTRIBUTING.md). Các lệnh trong Markdown chỉ chạy khi người đọc chủ động thực hiện.
