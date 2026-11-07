# SyncStream

Nền tảng livestream lớp học trên AWS: giảng viên phát trực tiếp, sinh viên xem và chat; sau buổi học hệ thống tự tạo bản xem lại có bản ghi lời, tóm tắt, chương và tìm kiếm.

Tài liệu thiết kế:

- [SRS v1.1](https://claude.ai/artifact/JAERqMzGt5bQL9BY6W3sZZ)
- [Kiến trúc v1.1](https://claude.ai/artifact/SV1XrmugMcV5XDbmnDrYQ6)
- [Kế hoạch công việc](https://docs.google.com/spreadsheets/d/1LvZ3oP9mpBPDdcD6uh6Mz-km1MF-DNlCgU6LErb3v5U/edit)

Bản markdown của SRS và Kiến trúc nằm trong `docs/` (xuất từ hai tài liệu trên, cập nhật 07/11/2026) để AI agent đọc; sửa ở bản gốc rồi xuất lại. Quy tắc cho agent: `AGENTS.md`.

## Cấu trúc

| Thư mục | Nội dung |
|---|---|
| `infra/` | AWS CDK (Python) cho hạ tầng tĩnh (VPC, NAT, RDS, ALB, ECS, S3, CloudFront, Cognito, EventBridge, Step Functions, IAM) |
| `backend/` | API chạy trên ECS Fargate sau ALB nội bộ |
| `pipeline/lambdas/` | Các Lambda của pipeline hậu kỳ (dispatcher, transcribe-step, summarize, publish, status-sync, reconciler, ask) |
| `pipeline/ffmpeg/` | Image FFmpeg cho bước tách âm thanh |
| `frontend/` | Web cho giảng viên và sinh viên |
| `spikes/` | Mã thử nghiệm của giai đoạn kiểm chứng (S0.x), không dùng cho production |
| `docs/` | Kết quả kiểm chứng, số liệu thí nghiệm, ảnh chụp cho báo cáo |

## Môi trường

- Tài khoản AWS `505464394550`, region `ap-south-1` (Mumbai)
- Mỗi thành viên dùng IAM user riêng, không dùng root. Bắt đầu: [docs/huong-dan-nhom.md](docs/huong-dan-nhom.md)
- API dev: https://dq0e5fo2btoub.cloudfront.net/api/docs
- LLM: lúc dev dùng TrollLLM (`gpt-6-luna`), demo final dùng DeepSeek; key lưu trong Secrets Manager, không commit vào repo

## Cách làm việc

Xem [CONTRIBUTING.md](CONTRIBUTING.md).
