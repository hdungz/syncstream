# 1. Chọn phần cần chạy

[Mục lục](../chay-local-windows.md) | [Tiếp: Chuẩn bị công cụ](02-chuan-bi-cong-cu.md)

## Mục tiêu

Trước khi cài đặt, cần biết mình muốn thử chức năng gì, phải chạy thành phần nào và dữ liệu nằm ở đâu. Chọn đúng phạm vi giúp tránh cài nhiều công cụ không cần thiết hoặc chẩn đoán nhầm lỗi giao diện thành lỗi database.

## 1.1. Bản đồ dự án

| Thành phần | Thư mục | Vai trò |
| --- | --- | --- |
| Frontend | `frontend/` | Hiển thị, tương tác, đăng nhập và gọi API. |
| Backend | `backend/` | Phân quyền, xử lý nghiệp vụ, đọc/ghi database và gọi AWS. |
| Database | PostgreSQL | Lưu lớp, enrollment, buổi học, chương, transcript và dữ liệu nghiệp vụ. |
| Hạ tầng | `infra/` | Định nghĩa tài nguyên AWS bằng CDK. |
| Pipeline | `pipeline/` | Xử lý sự kiện và hậu kỳ bài giảng theo kiến trúc dự án. |
| Tài liệu | `docs/` | Yêu cầu, kiến trúc, vận hành và kết quả thử nghiệm. |

Frontend, backend và database là các thành phần độc lập. Có thể frontend chạy nhưng backend tắt. Backend cũng có thể trả trang Swagger trong khi database lỗi. Vì vậy phải xác minh từng tầng.

Luồng local cơ bản:

```text
Trình duyệt -> Vite :5173 -> proxy /api -> FastAPI :8000 -> PostgreSQL :5432
```

Luồng này chưa bao gồm đầy đủ Cognito, IVS, S3, CloudFront hoặc AI. Chạy backend không cài những dịch vụ đó vào Windows.

## 1.2. Ba nguồn dữ liệu khác nhau

### Frontend mock

Trong môi trường phát triển, `VITE_MOCK=1` khiến frontend dùng fixture trong `frontend/src/mock/`. Các request nghiệp vụ được mock xử lý trong bộ nhớ thay vì gửi tới backend thật.

Mock phù hợp để thử bố cục, điều hướng, hộp thoại, vai trò và trạng thái được fixture hỗ trợ. Nó không kiểm chứng database, quyền backend hay dịch vụ AWS.

Tạo lớp rồi tải lại trang có thể làm dữ liệu vừa tạo biến mất. Đây là giới hạn của dữ liệu trong bộ nhớ, không phải PostgreSQL mất dữ liệu. Mock cũng không đồng nghĩa toàn bộ trang hoạt động ngoại tuyến: video thử có thể lấy từ nguồn công khai bên ngoài.

Các mã lớp mock gồm `CLOUD6`, `WEB202`, `DATA26`. Không dùng các mã đó để kết luận API local sai nếu chúng không tồn tại trong database local.

### Seed trong PostgreSQL local

Backend có lệnh seed riêng, tạo lớp **Điện toán đám mây - Nhóm 1**, mã `K7Q2XM` và các buổi mẫu. Đây không phải fixture frontend.

Dữ liệu nằm trong PostgreSQL. Nếu giữ container và volume, nó có thể tồn tại qua lần dừng/bật. Lệnh seed không tự chạy khi mở frontend hoặc khởi động backend.

Các tài khoản seed có định danh debug cố định. Tài khoản Cognito thật không tự được ghi danh vào lớp seed chỉ vì đã đăng nhập frontend.

### Dữ liệu trên AWS

Môi trường nhóm có tài khoản, lớp, bản ghi và cấu hình riêng. Đổi proxy sang localhost không tải dữ liệu AWS về máy. Ngược lại, tạo một lớp trong PostgreSQL local không tạo lớp trên môi trường nhóm.

Trước khi gửi request ghi, xác định URL đích. Không đoán môi trường từ màu giao diện, tên lớp hoặc tên tài khoản.

## 1.3. Lộ trình A: xem và chỉnh thiết kế

Dùng khi bạn muốn đổi khoảng cách, chữ, màu, bố cục, lịch hoặc hộp thoại.

Bạn cần Git, Node.js, npm và trình duyệt. Đọc [chuẩn bị công cụ](02-chuan-bi-cong-cu.md), rồi chạy [frontend mock](05-frontend.md). Chưa cần Docker, PostgreSQL hay tài khoản Cognito.

Điều kiện hoàn thành:

- Vite in ra địa chỉ và trang mở được.
- Có thể điều hướng tới dữ liệu mẫu.
- Thay đổi trong file giao diện xuất hiện sau khi lưu.
- Đã xem trạng thái cần thử trên kích thước màn hình phù hợp.

Kết quả này chỉ chứng minh phần frontend đang thử. Không dùng nó làm bằng chứng luồng phát trực tiếp thật đã đạt.

## 1.4. Lộ trình B: thử backend và API

Dùng khi muốn học request/response, quyền giáo viên/học sinh, migration, seed hoặc dữ liệu bền vững.

Bạn cần uv, Python 3.12, Docker và PostgreSQL 17. Đi theo [Docker](03-wsl-va-docker.md) → [backend](04-backend.md) → [API](06-api.md). Có thể thử bằng PowerShell và Swagger mà chưa mở frontend.

Điều kiện hoàn thành:

- Docker có Client và Server.
- PostgreSQL báo `accepting connections`.
- Migration và seed thành công.
- Health trả kết quả và API trả đúng lớp seed cho tài khoản debug.

Lộ trình này đủ để học nhiều phần backend không cần AWS, nhưng endpoint tạo buổi hoặc gọi AI vẫn có phụ thuộc bên ngoài.

## 1.5. Lộ trình C: frontend thật gọi backend local

Dùng khi cần kiểm tra request từ giao diện tới API trên máy. Cần cả Node/npm lẫn môi trường backend, đồng thời frontend cần cấu hình Cognito hợp lệ.

Frontend thật vẫn yêu cầu Cognito. Backend `DEBUG_AUTH=1` dùng tài khoản debug riêng, mặc định là học sinh mẫu khi không có header chọn vai trò. Vai trò hiển thị trên frontend có thể không trùng với tài khoản API debug.

Do đó, đây không tự trở thành môi trường xác thực hoàn chỉnh. Đọc phần giới hạn ở [chương frontend](05-frontend.md), và dùng request API có header rõ ràng để thử quyền debug.

Điều kiện hoàn thành:

- Frontend dùng đúng backend local qua proxy.
- Biết đang bật mock hay chế độ thật.
- Biết cách xác thực nào đang áp dụng ở mỗi phía.
- Các giới hạn Cognito/AWS được ghi nhận thay vì coi là lỗi cài đặt chung.

## 1.6. Lộ trình D: luồng thật trên AWS

Dùng khi mục tiêu là phát trực tiếp, chat thật, bản ghi thật, pipeline hoặc AI. Cần tài nguyên, quyền và cấu hình phù hợp của nhóm.

Đọc [AGENTS.md](../../AGENTS.md), [hướng dẫn nhóm](../huong-dan-nhom.md) và thiết kế trước khi thao tác. Không cần deploy AWS để hoàn thành các lộ trình local ở trên.

Thành công phải được xác minh bằng luồng thực tế và log tương ứng. Health check local hoặc trang đăng nhập mở được không thay thế bằng chứng vận hành trên AWS.

## 1.7. Chọn nhanh theo tình huống

| Tình huống | Bắt đầu từ đâu? |
| --- | --- |
| Cần chụp giao diện để thảo luận | Mock frontend. |
| Muốn xem dữ liệu còn sau restart không | Backend và PostgreSQL. |
| Đăng nhập xong không thấy lớp | Xác định backend, tài khoản và enrollment. |
| Swagger mở được nhưng API lỗi | Database, biến môi trường và xác thực. |
| Danh sách lớp chạy nhưng video lỗi | Phụ thuộc của endpoint playback và trạng thái buổi. |
| Muốn đóng góp tài liệu | Nhánh riêng, chỉnh Markdown, kiểm tra liên kết và review. |

## 1.8. Ghi lại môi trường trước khi nhờ hỗ trợ

```text
Mục tiêu:
Frontend: mock / thật / chưa chạy
URL frontend:
Backend: local / AWS
URL backend:
Database: local / môi trường nhóm
Xác thực backend: debug / Cognito
Chức năng đang thử:
Kết quả mong đợi:
Kết quả thực tế:
```

Không điền mật khẩu, token hoặc khóa vào mẫu. Chỉ cần thông tin đủ để người khác xác định tầng đang gặp vấn đề.

Đọc tiếp [chuẩn bị công cụ](02-chuan-bi-cong-cu.md), hoặc chuyển thẳng đến chương cần thiết nếu môi trường đã sẵn sàng.
