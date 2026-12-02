# 3. WSL, Docker và PostgreSQL

[Mục lục](../chay-local-windows.md) | [Trước: Công cụ](02-chuan-bi-cong-cu.md) | [Tiếp: Backend](04-backend.md)

## 3.1. Vai trò của từng lớp

| Khái niệm | Ý nghĩa trong hướng dẫn |
| --- | --- |
| WSL 2 | Nền tảng Linux trên Windows mà Docker Desktop có thể sử dụng. |
| Docker Desktop | Ứng dụng quản lý và khởi động môi trường Docker trên Windows. |
| Docker CLI | Lệnh `docker` trong terminal, gửi yêu cầu tới Engine. |
| Docker Engine | Thành phần thực sự tạo và chạy container. |
| Image | Bộ phần mềm mẫu dùng để tạo container, ở đây là `postgres:17`. |
| Container | Một phiên PostgreSQL có tên `syncstream-postgres`. |
| Volume | Vùng lưu dữ liệu database do Docker quản lý. |
| Port mapping | Ánh xạ cổng container ra địa chỉ/cổng trên Windows. |

Cài được CLI chưa có nghĩa Engine đang chạy. Tương tự, có Engine chưa có nghĩa PostgreSQL đã sẵn sàng nhận kết nối.

Chương này chỉ cần cho backend/database local. Nếu đang xem giao diện mock, có thể bỏ qua và đọc [frontend](05-frontend.md).

## 3.2. Kiểm tra WSL trước khi cài

Trong PowerShell:

```powershell
wsl --version
wsl --status
```

Nếu nhận thông tin phiên bản, ghi lại phiên bản khi cần hỗ trợ. Nếu báo chưa cài hoặc thiếu tính năng Windows, làm theo bước cài đặt phía dưới.

Không cần tự cài Ubuntu chỉ để chạy các ví dụ PowerShell trong bộ tài liệu này. Docker Desktop quản lý môi trường của nó; `docker-desktop` xuất hiện trong danh sách WSL không phải lỗi.

## 3.3. Cài WSL

Theo [Microsoft](https://learn.microsoft.com/en-us/windows/wsl/install), thao tác cài đặt tính năng có thể cần PowerShell **Run as administrator**. Để cài WSL mà không cài thêm distribution mặc định:

```powershell
wsl --install --no-distribution
```

Ý nghĩa tùy chọn `--no-distribution` có trong [tham chiếu lệnh WSL](https://learn.microsoft.com/en-us/windows/wsl/basic-commands). Chờ cài xong, đọc thông báo và restart nếu Windows yêu cầu.

Khi máy báo thiếu Virtual Machine Platform, có thể bật tính năng theo [hướng dẫn Microsoft](https://learn.microsoft.com/en-us/windows/wsl/install-manual). Lệnh sau chạy trong PowerShell quản trị, không tự restart:

```powershell
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
```

Nếu công cụ trả mã `3010`, cần khởi động lại để hoàn tất. Lưu công việc trước khi tự chọn Restart. Bật tính năng Windows không bảo đảm BIOS/UEFI đã bật ảo hóa; hai điều kiện này cần phân biệt.

Nếu lỗi nhắc tới virtualization trong firmware, kiểm tra hướng dẫn của nhà sản xuất máy. Không đổi các tùy chọn BIOS khác một cách ngẫu nhiên. Với máy ảo hoặc máy do tổ chức quản lý, có thể cần quản trị viên hỗ trợ khả năng ảo hóa.

## 3.4. Cài và khởi động Docker Desktop

Cài từ [trang Docker chính thức](https://docs.docker.com/desktop/setup/install/windows-install/). Chọn backend WSL 2 theo hướng dẫn phù hợp máy, hoàn tất các bước của trình cài và restart nếu được yêu cầu.

Mở Docker Desktop từ Start Menu. Việc cài xong không tự bảo đảm Engine đã khởi động. Chờ trạng thái sẵn sàng, sau đó kiểm tra:

```powershell
docker version
docker ps
```

`docker version` cần có cả Client và Server. `docker ps` thành công nhưng chỉ hiện tiêu đề là bình thường nếu chưa có container nào chạy.

Nếu có nhiều Docker context, xem context đang dùng:

```powershell
docker context ls
```

Không tự chuyển context khi chưa biết context đó trỏ tới đâu. Mục tiêu của hướng dẫn là Engine local của Docker Desktop, không phải một host từ xa.

## 3.5. Kiểm tra trước khi tạo PostgreSQL

```powershell
docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}'
Get-NetTCPConnection -State Listen -LocalPort 5432 -ErrorAction SilentlyContinue
```

Nếu đã có `syncstream-postgres`, xem trạng thái của nó. Nếu đang dừng, dùng `docker start` ở mục 3.8. Không tạo lại hoặc xóa container chỉ vì lệnh `docker run` báo trùng tên.

Nếu cổng 5432 đang được một PostgreSQL khác sử dụng, xác định tiến trình trước. Có thể dùng cổng host 5433 cho container mới, nhưng phải sửa `DATABASE_URL` tương ứng. Không tắt tiến trình chỉ dựa vào số cổng.

## 3.6. Tạo database local lần đầu

Đoạn này dành cho trường hợp **chưa có container cùng tên**. Dùng named volume để dễ nhận diện dữ liệu:

```powershell
docker volume create syncstream-postgres-data
docker run -d --name syncstream-postgres -e POSTGRES_USER=syncstream -e POSTGRES_PASSWORD=local -e POSTGRES_DB=syncstream -p 127.0.0.1:5432:5432 -v syncstream-postgres-data:/var/lib/postgresql/data postgres:17
```

Đọc từng phần của lệnh:

| Tham số | Ý nghĩa |
| --- | --- |
| `-d` | Chạy container nền. |
| `--name syncstream-postgres` | Tên dùng trong các lệnh kiểm tra, start, stop. |
| `POSTGRES_USER=syncstream` | Tài khoản database local được khởi tạo. |
| `POSTGRES_PASSWORD=local` | Mật khẩu ví dụ chỉ dành cho local. |
| `POSTGRES_DB=syncstream` | Tên database được tạo lúc khởi tạo. |
| `127.0.0.1:5432:5432` | Chỉ công bố cổng trên loopback của máy. |
| `-v ...:/var/lib/postgresql/data` | Lưu dữ liệu PostgreSQL 17 trong volume đã đặt tên. |
| `postgres:17` | Dùng dòng phiên bản PostgreSQL 17 của dự án. |

Không thay bằng tag `latest` chỉ để có phiên bản mới hơn. Cấu trúc dữ liệu và yêu cầu dự án cần được đánh giá trước khi đổi major version.

Lần đầu Docker tải image từ registry; các lần sau có thể tái sử dụng image. Mã container được in ra chỉ xác nhận container đã được tạo, chưa xác nhận database đã sẵn sàng.

### Nếu đã tạo container bằng hướng dẫn cũ

Bản hướng dẫn trước có thể đã tạo PostgreSQL mà không đặt tên volume. Hãy tiếp tục dùng container đang có; không xóa và thay bằng lệnh mới. Có thể xem vị trí mount bằng:

```powershell
docker inspect syncstream-postgres --format '{{json .Mounts}}'
```

Volume vô danh vẫn có thể giữ dữ liệu. Đổi cách đặt tên volume là công việc di chuyển dữ liệu riêng, không cần thiết để chạy project.

## 3.7. Xác nhận PostgreSQL sẵn sàng

```powershell
docker exec syncstream-postgres pg_isready -U syncstream -d syncstream
docker logs --tail 40 syncstream-postgres
```

`pg_isready` cần báo `accepting connections`. Nếu đang khởi tạo, chờ một chút rồi kiểm tra lại. Chưa đạt thì không chạy migration.

Có thể xác minh database đọc được bằng SQL chỉ đọc:

```powershell
docker exec syncstream-postgres psql -U syncstream -d syncstream -c 'SELECT current_database(), version();'
```

Kết quả phải cho biết database `syncstream` và PostgreSQL phù hợp. Đây là bước sâu hơn kiểm tra cổng mở: TCP mở không chứng minh tài khoản/database đúng.

## 3.8. Dừng và bật lại mà giữ dữ liệu

Kết thúc phiên local:

```powershell
docker stop syncstream-postgres
```

Phiên sau, mở Docker Desktop rồi:

```powershell
docker start syncstream-postgres
docker exec syncstream-postgres pg_isready -U syncstream -d syncstream
```

`stop` không có nghĩa `remove`. Container đang dừng vẫn xuất hiện trong `docker ps -a`. Không cần chạy lại `docker run` mỗi ngày.

Không dùng `docker system prune`, `docker volume prune` hoặc xóa volume để sửa lỗi kết nối khi chưa hiểu dữ liệu nào sẽ mất. Volume không phải backup; muốn bảo vệ dữ liệu quan trọng cần quy trình backup riêng đã được kiểm chứng.

Các biến khởi tạo `POSTGRES_*` chủ yếu áp dụng khi khởi tạo vùng dữ liệu rỗng. Sửa mật khẩu trong một lệnh `docker run` mới không tự đổi mật khẩu đã lưu trong database cũ.

## 3.9. Lỗi theo từng lớp

| Hiện tượng | Kiểm tra đầu tiên | Hướng xử lý |
| --- | --- | --- |
| Không nhận lệnh `docker` | PATH, cài Docker | Mở lại terminal sau cài đặt. |
| Không tìm thấy named pipe | Docker Desktop/Engine | Mở Desktop, đợi Engine, thử `docker version`. |
| WSL báo thiếu tính năng | WSL và Virtual Machine Platform | Hoàn tất cài, restart nếu yêu cầu. |
| Báo virtualization | Firmware và nền tảng Windows | Kiểm tra theo tài liệu Microsoft/nhà sản xuất. |
| Container trùng tên | `docker ps -a` | Dùng container có sẵn, không tạo lại. |
| Cổng 5432 bị chiếm | PID đang nghe | Xác định ứng dụng hoặc chọn host port khác. |
| Container tự thoát | `docker logs` | Đọc lỗi thật trước khi sửa cấu hình. |
| `password authentication failed` | DB URL và dữ liệu đã khởi tạo | Đối chiếu user/password thật của container đang dùng. |

Không gửi toàn bộ `docker inspect` hoặc biến môi trường lên chat nếu có dữ liệu riêng. Các ví dụ `--format` ở trên chỉ lấy thông tin hẹp cần chẩn đoán.

## 3.10. Điều kiện chuyển sang backend

- Docker CLI liên lạc được với Engine local.
- Container PostgreSQL đang chạy.
- `pg_isready` thành công.
- Đã biết user, database, host port và volume đang dùng.
- Chưa xóa dữ liệu cũ trong quá trình xử lý lỗi.

Tiếp theo: [backend](04-backend.md). Tham khảo thêm [Docker volumes](https://docs.docker.com/engine/storage/volumes/) khi cần hiểu vòng đời dữ liệu.
