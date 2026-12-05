# SyncStream

Nền tảng livestream lớp học trên AWS. Giảng viên phát trực tiếp bằng OBS, sinh viên xem và trò chuyện trong lớp. Hết buổi,
hệ thống tự tạo bản xem lại kèm bản ghi lời, tóm tắt, chia chương, tìm kiếm theo nội dung và trợ giảng AI hỏi đáp trên
chính buổi học.

Đồ án môn Điện toán đám mây, Nhóm 3.

![Kiến trúc SyncStream trên AWS](docs/images/kien-truc.png)

## Chức năng

| Nhóm | Chức năng |
|---|---|
| Lớp học | Giảng viên tạo lớp, chia sẻ mã lớp; sinh viên tham gia bằng mã. Học phần theo tuần, tài liệu, bài tập và nộp bài |
| Buổi học | Lên lịch, phát trực tiếp qua OBS (RTMPS), sửa tiêu đề và giờ, xóa buổi. Buổi chỉ kết thúc khi giảng viên bấm kết thúc |
| Xem trực tiếp | Độ trễ thấp, chất lượng thích ứng theo mạng (720p, 480p, 360p, 160p, chỉ âm thanh), sinh viên chọn tay được; trò chuyện thời gian thực |
| Xem lại | Bản ghi tự lưu lên S3, phát lại qua CloudFront có cookie ký; bản ghi lời có mốc thời gian, tóm tắt và chương |
| Tìm kiếm | Tìm trong bản ghi lời của lớp, bấm kết quả để nhảy tới đúng đoạn video |
| Trợ giảng AI | Hỏi đáp về buổi học đang xem, câu trả lời kèm mốc thời gian để tua tới; gửi kèm khung hình đang xem |

## Giao diện

| | |
|---|---|
| ![Danh sách lớp của giảng viên](docs/images/lop-hoc.png) Danh sách lớp của giảng viên | ![Trang lớp của sinh viên](docs/images/trang-lop.png) Trang lớp: bản ghi mới nhất và học phần |
| ![Xem trực tiếp](docs/images/xem-truc-tiep.png) Xem trực tiếp, chọn chất lượng và trò chuyện | ![Xem lại và trợ giảng AI](docs/images/xem-lai-tro-giang.png) Xem lại, chương và trợ giảng AI |
| ![Nộp bài tập](docs/images/bai-tap.png) Nộp bài tập | |

## Kiến trúc

**Luồng trực tiếp.** Giảng viên phát vào Amazon IVS (kênh ADVANCED_HD, low latency), sinh viên xem bằng token ES384 do API
ký. Trò chuyện qua IVS Chat. IVS tự ghi HLS vào S3.

**Luồng ứng dụng.** CloudFront phục vụ web tĩnh từ S3 và chuyển `/api/*` vào ALB nội bộ qua VPC origin, tới API FastAPI
chạy trên ECS Fargate (ARM). Dữ liệu nằm trong RDS PostgreSQL ở subnet riêng. Đăng nhập bằng Cognito (nhóm `teacher`
cho giảng viên).

**Pipeline hậu kỳ theo sự kiện.** Khi IVS báo ghi hình xong, EventBridge gọi Lambda dispatcher; dispatcher khởi động Step
Functions Standard: FFmpeg trên Fargate tách âm thanh, Amazon Transcribe nhận dạng lời nói, Amazon Bedrock (Claude Haiku
4.5) tóm tắt và chia chương, rồi công bố kết quả, chuyển buổi sang `READY`. Status-sync ghi nhận lỗi, reconciler đối soát
định kỳ những buổi bị kẹt. Cảnh báo gửi qua SNS.

![Pipeline hậu kỳ](docs/images/pipeline-hau-ky.png)

| Lớp | Dịch vụ |
|---|---|
| Phát và xem | Amazon IVS, IVS Chat, CloudFront |
| Ứng dụng | ECS Fargate, ALB nội bộ, RDS PostgreSQL, Cognito, S3 |
| Hậu kỳ | EventBridge, Lambda, Step Functions, Transcribe, Bedrock |
| Mạng và bảo mật | VPC 2 AZ, NAT instance, Secrets Manager, IAM theo quyền tối thiểu |
| Vận hành | CloudWatch (log, dashboard, alarm), SNS, GitHub Actions qua OIDC |

Thiết kế chi tiết: [Kiến trúc](<docs/SyncStream — Kiến trúc cloud trên AWS.md>), [SRS](<docs/SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>),
[lưu lượng và chi phí](docs/luu-luong-va-chi-phi.md), [báo cáo AWS](docs/bao-cao-aws.md).

## Cấu trúc thư mục

| Thư mục | Nội dung |
|---|---|
| `infra/` | AWS CDK (Python), 5 stack: Network (VPC, NAT instance), Data (RDS, S3, khóa IVS), Auth (Cognito), App (ALB, ECS, CloudFront, web), Pipeline (EventBridge, Step Functions, Lambda, cảnh báo) |
| `backend/` | API FastAPI trên ECS Fargate; migration Alembic trong `backend/alembic/` |
| `pipeline/lambdas/` | Lambda hậu kỳ: dispatcher (kèm publish, status-sync, reconciler), transcribe-step, summarize |
| `pipeline/ffmpeg/` | Image FFmpeg tách âm thanh |
| `pipeline/statemachine/` | Định nghĩa Step Functions (ASL) |
| `frontend/` | Web cho giảng viên và sinh viên (React, Vite, TypeScript) |
| `scripts/` | Bật, tắt môi trường; thực nghiệm E1–E3 và thử tải k6 ([THUC-NGHIEM.md](scripts/THUC-NGHIEM.md)) |
| `spikes/` | Mã kiểm chứng giai đoạn S0.x, không dùng cho production |
| `docs/` | Tài liệu thiết kế, kết quả thực nghiệm, báo cáo |

## Chạy trên máy, không cần AWS

Cần Node.js 22.12+, [uv](https://docs.astral.sh/uv/), Docker.

```bash
cd frontend && npm ci && npm run dev:mock      # giao diện với dữ liệu mẫu, mở http://localhost:5173
```

Chạy API với PostgreSQL local: [backend/README.md](backend/README.md), mục "Chạy local".

## Test

| Phần | Lệnh |
|---|---|
| Backend | `cd backend && uv run pytest -q` (cần Docker) |
| Dispatcher | `uv run --python 3.12 --with pytest --with "psycopg[binary]" --with boto3 pytest -q -p no:cacheprovider pipeline/lambdas/dispatcher/tests` (cần Docker) |
| Web | `cd frontend && npx tsc --noEmit && npm run lint && npm test && npm run build` |
| Hạ tầng | `cd infra && uv run pytest -q` và `npx aws-cdk@2.1147.0 synth` |

## Triển khai

Hạ tầng triển khai hoàn toàn bằng CDK, cấu hình trong [infra/syncstream_infra/config.py](infra/syncstream_infra/config.py)
(đổi qua biến môi trường `SYNCSTREAM_*`). Hướng dẫn cho thành viên mới: [docs/huong-dan-nhom.md](docs/huong-dan-nhom.md).

```bash
cd infra
npx aws-cdk@2.1147.0 diff --all --profile <profile>
npx aws-cdk@2.1147.0 deploy --all --profile <profile>
```

Tắt các phần tính tiền theo giờ khi không dùng (API về 0 task, dừng RDS và NAT instance), bật lại mất 5–10 phút:

```bash
AWS_PROFILE=<profile> ./scripts/aws-pause.sh
AWS_PROFILE=<profile> ./scripts/aws-resume.sh
```

Chi phí nền khi chạy 24/7 khoảng 71 USD/tháng, chưa tính giờ phát IVS (chi tiết ở
[docs/luu-luong-va-chi-phi.md](docs/luu-luong-va-chi-phi.md)).

## Môi trường của nhóm

- Tài khoản AWS `505464394550`, region `ap-south-1` (Mumbai). Mỗi thành viên dùng IAM user riêng, không dùng root.
- LLM: Amazon Bedrock, Claude Haiku 4.5 qua inference profile global.
- Tài liệu gốc: [SRS v1.1](https://claude.ai/artifact/JAERqMzGt5bQL9BY6W3sZZ), [Kiến trúc v1.1](https://claude.ai/artifact/SV1XrmugMcV5XDbmnDrYQ6),
  [kế hoạch công việc](https://docs.google.com/spreadsheets/d/1LvZ3oP9mpBPDdcD6uh6Mz-km1MF-DNlCgU6LErb3v5U/edit). Bản markdown trong
  `docs/` để AI agent đọc; quy tắc cho agent ở [AGENTS.md](AGENTS.md).
- Cách làm việc: [CONTRIBUTING.md](CONTRIBUTING.md).
