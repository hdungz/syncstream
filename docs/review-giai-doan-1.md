# Review giai đoạn 1 (S1.01–S1.12) trước khi deploy

Làm qua đêm 06/11/2026 trên nhánh `s1-stage1`. Code backend, dispatcher và web do Codex (`gpt-6.1-sol`, high) viết theo brief; Claude viết hạ tầng, image ffmpeg, script và kiểm tra mọi phần. **Chưa deploy gì ngoài bước 1** (xem mục 4).

## 1. Thay đổi theo commit

| Commit | Việc | Nội dung |
|---|---|---|
| `3071420` | S1.05 | Cặp khóa ES384 cho xem có xác thực (public key trong `infra/keys/`, private key trong secret `syncstream/dev/ivs-playback`); log IVS Chat vào CloudWatch Logs `/syncstream/dev/ivs-chat` |
| `a92a321` | S1.03, S1.11 | Bucket web riêng tư + OAC, CloudFront: `/api/*` → ALB, còn lại → web, rewrite SPA; image ffmpeg `pipeline/ffmpeg/` |
| `77c2801` | S1.06, S1.04 | PostgreSQL bằng SQLAlchemy 2 + Alembic (migration tự chạy khi khởi động, có advisory lock); full-text `simple` + `unaccent`; API kiểm access token Cognito |
| `2cecb8b` | S1.07–S1.09 | API tạo kênh IVS + phòng chat theo buổi, stream key, token xem 10 phút, chat token; Lambda `dispatcher` + rule EventBridge + DLQ; stack `Pipeline` có task definition ffmpeg |
| `c5b978f` | S1.10 | Web React + Vite + TS tiếng Việt: đăng ký/đăng nhập Cognito, lớp, buổi, trang phát (hướng dẫn OBS), xem trực tiếp + chat (giáo viên xóa tin, ngắt kết nối) |
| `8ec22b6` | Hạ tầng | VPC origin có ID cố định, quyền IAM cho API, API 1–3 task; `scripts/aws-pause.sh`, `scripts/aws-resume.sh` |
| `4bf120d` | S1.10 | Làm lại giao diện theo sản phẩm thật: thẻ lớp kiểu Google Classroom, danh sách buổi kiểu Canvas/Teams, trang trực tiếp kiểu Twitch (player + cột chat), trang đã xử lý kiểu Khan Academy (mục lục chương bên trái), đăng nhập dạng thẻ đơn giản. Thêm `npm run dev:mock` để xem mọi màn hình bằng dữ liệu mẫu, không cần AWS |

Xem giao diện ở máy: `cd frontend && npm ci && npm run dev:mock`, mở `http://localhost:5173/` (đổi vai trò Giáo viên/Sinh viên ở menu góc phải; trang trực tiếp: `/sessions/live`, đã xử lý: `/sessions/ready`).

S1.01, S1.02 xong từ trước (S1.02 đã kiểm: RDS bắt buộc TLS, kết nối được từ trong VPC bằng TLS 1.3, không TLS bị từ chối, từ internet không vào được).

## 2. Đã kiểm tra

| Phần | Cách kiểm | Kết quả |
|---|---|---|
| Backend | `uv run pytest -q` (Postgres 17 trong Docker) | 59 passed |
| Backend image | Chạy image với Postgres local | Migration chạy, `/healthz` 200, không token → 401, header debug bị bỏ qua |
| Dispatcher | 24 test với sự kiện mẫu (trùng, sai thứ tự, ghi hình thứ hai, lỗi) | 24 passed |
| Dispatcher bundle | Import trong image Lambda Python 3.12 ARM64 | `psycopg` binary aarch64 chạy được |
| ffmpeg | HLS giả 20 giây → audio | `audio.m4a` 20,03 giây |
| Web | build, `tsc`, lint, 30 test; xem từng màn hình ở chế độ dữ liệu mẫu, desktop + mobile | Qua, không cuộn ngang trên mobile |
| Hạ tầng | `cdk synth --all`, `cdk diff --all` | 5 stack synth được; diff ở mục 3 |

**Chưa kiểm được (cần deploy và người thật):** đăng ký/đăng nhập Cognito thật, tạo kênh IVS từ API, phát OBS, xem có token, chat, sự kiện IVS → dispatcher → trạng thái, ffmpeg trên bản ghi thật.

## 3. Sẽ deploy gì (`cdk diff`)

| Stack | Thay đổi |
|---|---|
| Network | Không đổi |
| Data, Auth | Chỉ thêm output export (để stack khác tham chiếu) |
| App | Thêm bucket web, CloudFront Function, OAC, deploy web; **VPC origin thay một lần** (mới tạo trước, cũ xóa sau); task definition API revision mới (code mới, `DEBUG_AUTH=0`, env IVS); thêm quyền IVS, IVS Chat, đọc secret khóa, `cognito-idp:AdminGetUser`; autoscaling 1–3 task |
| Pipeline (mới) | Lambda `syncstream-dev-dispatcher` trong VPC, rule `syncstream-dev-ivs-events`, SQS DLQ, task definition `syncstream-dev-ffmpeg` (1 vCPU, 2 GB, 30 GB đĩa) |

Thứ tự và lệnh (cần Docker đang chạy; nếu đã tạm dừng thì chạy `aws-resume.sh` trước):

```bash
AWS_PROFILE=hdung ./scripts/aws-resume.sh
cd frontend && npm ci && npm run build && cd ..
cd infra
npx aws-cdk@2.1147.0 diff --all --profile hdung
npx aws-cdk@2.1147.0 deploy SyncStream-dev-Data SyncStream-dev-Auth SyncStream-dev-App SyncStream-dev-Pipeline --profile hdung
```

App mất khoảng 15–20 phút (VPC origin, CloudFront).

**Nếu lỗi:** CloudFormation tự rollback stack; ECS có circuit breaker quay về task cũ; code có thể revert theo commit ở mục 1. Dữ liệu RDS và bucket ghi hình không bị đụng.

## 4. Đã deploy trước khi có yêu cầu chờ review

Chỉ bước 1 (stack Data, chỉ thêm tài nguyên): playback key pair `syncstream-dev`, secret `syncstream/dev/ivs-playback` (đã đặt private key), log group `/syncstream/dev/ivs-chat`, logging configuration IVS Chat. Đã xóa kênh và khóa của spike S0.03.

## 5. Quyết định cần Lead xem

1. **Log chat ghi vào CloudWatch Logs, không vào S3 `chat-logs/`** như SRS 6.4: ghi vào S3 làm IVS Chat tự sửa bucket policy, xung đột với bucket policy CDK quản lý. CloudWatch còn nhanh hơn (≈10 giây so với ≈5 phút). Cần ghi vào CHANGELOG SRS.
2. **Hạ tầng dùng CDK Python** thay Terraform: tài liệu kiến trúc và sheet còn ghi Terraform.
3. **API dùng access token** Cognito (không phải ID token); tên hiển thị trong chat lấy bằng `AdminGetUser`, cache 5 phút.
4. **Bản xem lại (replay) để giai đoạn 2**: API vẫn trả URL mẫu khi RECORDED; web hiện thông báo "Bản xem lại sẽ có ở giai đoạn 2".
5. **Dispatcher:** nếu sự kiện "Recording End" của bản ghi thứ hai đến trùng, `extra_recording_count` tăng hai lần (chỉ dùng để cảnh báo, không ảnh hưởng pipeline).
6. **Ask the Lecture** vẫn là logic đơn giản đọc từ DB (FR-15 là Should, làm ở giai đoạn sau).

## 6. Sau khi deploy: kịch bản thử CP2 (cần Lead)

1. Mở `https://dq0e5fo2btoub.cloudfront.net/`, đăng ký 1 tài khoản giáo viên + 3 học sinh (email thật để nhận mã).
2. Báo Claude gán nhóm `teacher` cho tài khoản giáo viên.
3. Giáo viên tạo lớp, học sinh ghi danh bằng mã, giáo viên tạo buổi.
4. Trang buổi học → lấy server + stream key → OBS phát ~10 phút; 3 học sinh xem và chat.
5. Dừng OBS; kiểm trạng thái LIVE → ENDED → RECORDED và bản ghi trên S3 (S0.04).
6. Kiểm token: mở playlist không token / token hết hạn phải bị chặn (S0.03).
7. Sau đó: bucket policy Deny `ivs/*` + ghi thử lại (S1.05, điểm 13), chạy tay pipeline trên bản ghi (S1.12).

## 7. Chi phí và tạm dừng

Đang chạy: khoảng 1,5 USD/ngày. Đêm 06/11 đã chạy `scripts/aws-pause.sh` (API 0 task, RDS dừng, NAT dừng) → còn khoảng 0,7 USD/ngày. Bật lại bằng `scripts/aws-resume.sh` (5–10 phút). RDS dừng tự bật lại sau 7 ngày.
