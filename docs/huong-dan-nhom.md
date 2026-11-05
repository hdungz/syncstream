# Hướng dẫn bắt đầu cho thành viên

Nền đã dựng xong ngày 06/11/2026: mạng, database, đăng nhập và API chạy thật trên AWS. Mỗi người làm phần của mình theo sheet công việc, bám theo mẫu có sẵn.

## 1. Tài khoản AWS

- Đăng nhập Console: https://505464394550.signin.aws.amazon.com/console
- Username: `phuc`, `trang`, `theanh` (Lead gửi mật khẩu tạm riêng). Lần đầu đăng nhập phải đổi mật khẩu.
- Ngay sau đó bật MFA: góc phải → Security credentials → Assign MFA device.
- Region luôn là **Asia Pacific (Mumbai) ap-south-1**. Mọi tài nguyên của dự án có tag `project=syncstream`.
- Không tạo tài nguyên bằng tay trên Console nếu đã có trong `infra/`; thêm vào CDK rồi mở PR.

CLI (cần AWS CLI v2):

```bash
aws login --profile <username> --region ap-south-1
aws sts get-caller-identity --profile <username>
```

Đăng nhập trong trình duyệt bằng **IAM user** (Account ID `505464394550`), không phải root.

## 2. Repo và cách làm việc

```bash
git clone https://github.com/hdungz/syncstream.git
```

- Đọc `CONTRIBUTING.md`: mỗi việc một nhánh theo mã trong sheet, mở PR, 1 người duyệt.
- `backend/README.md`: chạy API ở máy, cách dùng header `X-Debug-Role`.
- `infra/README.md`: CDK, các stack đã có và giá trị Outputs.
- `docs/`: kết quả các spike S0.x.

## 3. Đã có sẵn để dùng

| Thứ | Ở đâu |
|---|---|
| API thật (dữ liệu mẫu) | https://dq0e5fo2btoub.cloudfront.net/api/docs |
| Spec API | `backend/openapi.json` hoặc `/api/openapi.json` |
| Cognito user pool / web client | `ap-south-1_ptfzU8wIL` / `cbe4tg153g8dhckl2fssq238p` |
| Bucket ghi hình | `syncstream-recordings-505464394550` |
| Database | RDS PostgreSQL 17, secret `syncstream/dev/db` (chỉ vào được từ trong VPC) |

## 4. Bắt đầu theo vai trò

- **Frontend (S0.11 trở đi):** dựng web gọi thẳng API ở trên. Tạm gửi header `X-Debug-Role: teacher` hoặc `student`; đăng nhập Cognito thay vào sau (S1.04). Dữ liệu mẫu có đủ 3 kiểu buổi: READY, PROCESSING, SCHEDULED.
- **Backend:** tìm `TODO(Sx.xx)` trong `backend/app/` theo mã việc của mình. Sửa model trong `app/models.py` là sửa hợp đồng: báo cả nhóm và sinh lại `openapi.json`.
- **Cloud Infra:** stack mới hoặc sửa stack trong `infra/syncstream_infra/`, luôn `cdk diff` trước, PR cho Lead duyệt.

## 5. Chi phí

Hạ tầng dev tốn khoảng 1,5 USD mỗi ngày khi để chạy. Không tạo thêm NAT Gateway, RDS Multi-AZ, instance lớn hay tài nguyên ở region khác. Thấy gì lạ thì báo Lead.
