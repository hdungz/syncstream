# SyncStream: đã làm những gì (tới 13/11/2026)

Tài liệu này để Lead và nhóm đọc một lần là nắm được hệ thống đang có gì, nằm ở đâu, chạy thế nào và còn thiếu gì. Chi tiết yêu cầu xem SRS, chi tiết thiết kế xem tài liệu kiến trúc; ở đây chỉ kể lại những gì **đã thật sự làm**.

> Mục 1–9 viết ngày 06/11 (hết giai đoạn 1). Những gì làm từ 09/11 tới 13/11 (giai đoạn 2 và sau MVP) ở **mục 10**.

## 1. Tóm tắt trong 5 dòng

- **Giai đoạn 0 (kiểm chứng):** đã thử trước các điểm rủi ro: Transcribe tiếng Việt, LLM tóm tắt, quota, Redrive của Step Functions, đơn giá. S0.03 và S0.04 đạt trong lần phát thử 06/11.
- **Giai đoạn 1 (phát trực tiếp):** đã có đủ code cho một buổi học từ đầu tới cuối: đăng ký, tạo lớp, tạo buổi, phát OBS, xem có token, chat, tự cập nhật trạng thái khi dừng phát, tách âm thanh từ bản ghi.
- **Hạ tầng:** 5 stack AWS CDK (Python) trên tài khoản `505464394550`, region `ap-south-1` (Mumbai).
- **Giai đoạn 2 và sau MVP (tới 13/11):** pipeline tự động, xem lại bằng signed cookie, tìm kiếm có LLM, trợ giảng AI, Modules kiểu Canvas đã chạy trên AWS (mục 10).
- **Đã deploy và test trên AWS ngày 06/11:** 38/38 kiểm tra đạt (mục 6). Hạ tầng đã tạm dừng sau test.
- **Code:** nhánh `s1-stage1`, PR [hdungz/syncstream#2](https://github.com/hdungz/syncstream/pull/2).

## 2. Một buổi học chạy qua hệ thống thế nào

```
Giáo viên (OBS) ──RTMPS──► IVS (kênh riêng của buổi) ──ghi hình──► S3 ivs/v1/...
                               │  │                                  │
Học sinh (web) ◄──HLS + token──┘  └─ sự kiện Stream/Recording ──► EventBridge ──► Lambda dispatcher ──► RDS (trạng thái)
     │                                                                                                     ▲
     ├──HTTPS──► CloudFront ──► web tĩnh (S3)                                                              │
     │              └─ /api/* ──► ALB nội bộ ──► API FastAPI trên ECS Fargate ─────────────────────────────┘
     └──WebSocket──► IVS Chat (phòng riêng của buổi)
```

Theo thứ tự:

1. **Đăng nhập.** Web dùng Cognito (Amplify). Mỗi lời gọi API gửi kèm *access token*; API tự kiểm chữ ký token. Ai thuộc nhóm `teacher` trong Cognito là giáo viên, còn lại là học sinh.
2. **Tạo lớp, ghi danh.** Giáo viên tạo lớp và nhận mã lớp; học sinh nhập mã để vào lớp. Người ngoài lớp gọi API của lớp sẽ nhận 404, như thể lớp không tồn tại.
3. **Tạo buổi.** API tạo **một kênh IVS và một phòng chat riêng cho buổi đó** (tên `ss-{session_id}`), rồi lưu vào RDS. Lỗi giữa chừng thì xóa những gì vừa tạo, không để kênh mồ côi.
4. **Phát.** Trang buổi học cho giáo viên địa chỉ máy chủ và stream key để dán vào OBS.
5. **Xem.** Kênh IVS ở chế độ cần xác thực. Học sinh mở trang thì API ký một token (ES384, hết hạn sau 10 phút) bằng khóa riêng nằm trong Secrets Manager. Không có token hoặc token sai thì IVS không cho xem.
6. **Chat.** API cấp chat token; trình duyệt nói chuyện thẳng với IVS Chat, không qua API. Giáo viên có thêm quyền xóa tin và ngắt kết nối người khác. Log chat lưu ở CloudWatch Logs.
7. **Rớt mạng và kết thúc buổi.** IVS gửi sự kiện qua EventBridge tới Lambda `dispatcher`. OBS rớt mạng chỉ làm buổi hiện "giáo viên đang mất kết nối"; phát lại là xem tiếp, buổi vẫn LIVE. Buổi chỉ chuyển `ENDED` khi giáo viên bấm **Kết thúc buổi học**: API ngắt luồng và xóa stream key. Mỗi lần IVS ghi một mảnh (rớt lâu hơn 60 giây sẽ thành mảnh mới) được lưu vào bảng `session_recordings`; khi buổi đã kết thúc và mảnh cuối đóng thì `RECORDING` → `RECORDED`. Mọi cập nhật đều có điều kiện, nên sự kiện trùng hay đến sai thứ tự không làm hỏng trạng thái. Web hỏi `/status` mỗi 3 giây nên tự đổi giao diện.
8. **Tách âm thanh.** Task ffmpeg trên Fargate tải bản ghi HLS về đĩa tạm, xuất `derived/{session_id}/audio.m4a` (mono 16 kHz) cho Transcribe. Giai đoạn 1 chạy tay; giai đoạn 2 Step Functions sẽ gọi tự động.

## 3. Giai đoạn 0: những gì đã kiểm chứng

| Việc | Kết quả | Tài liệu |
|---|---|---|
| S0.01 | Khung repo, README, quy ước làm việc | `README.md`, `CONTRIBUTING.md` |
| S0.02 | Budget, tài khoản IAM cho thành viên trên `505464394550` | `docs/huong-dan-nhom.md` |
| S0.05 | Transcribe `vi-VN` dùng được; bài 61 phút xử lý xong trong khoảng 5% độ dài | `docs/s0.05-s0.06-transcribe-llm.md` |
| S0.06 | LLM tóm tắt và chia chương ra JSON đúng mẫu. Lúc dev dùng TrollLLM `gpt-6-luna`, demo cuối đổi sang DeepSeek | như trên |
| S0.07 | Quota Fargate vCPU đã được tăng; quota Lambda vẫn đang chờ AWS duyệt | `docs/s0.07-s0.08-s0.09-quota-redrive-gia.md` |
| S0.08 | Đã chứng minh: ffmpeg thoát lỗi thì bước lỗi thật; Retry và Redrive chạy lại chính ffmpeg | như trên |
| S0.09 | Đơn giá ap-south-1 lấy từ Pricing API | như trên |
| S0.10 | Khung FastAPI và spec OpenAPI (hợp đồng API cho frontend) | `backend/` |
| S0.03, S0.04 | Đạt khi phát thử ngày 06/11: token xem chặn đúng, bản ghi S3 đúng cấu trúc | mục 6 |

## 4. Giai đoạn 1: từng phần nằm ở đâu

| Phần | Thư mục | Làm gì | Đã kiểm thế nào |
|---|---|---|---|
| Hạ tầng | `infra/` | 5 stack CDK Python (mục 5) | `cdk synth`, `cdk diff`, đã deploy |
| API | `backend/app/` | FastAPI: `auth.py` kiểm token Cognito; `aws.py` gọi IVS, IVS Chat, Secrets Manager, Cognito; `routers/` là các endpoint; `deps.py` kiểm ai được xem gì | 59 test với PostgreSQL 17 thật (Docker) |
| Cơ sở dữ liệu | `backend/app/db/`, `backend/alembic/` | Bảng lớp, ghi danh, buổi (3 cột trạng thái), chương, đoạn bản ghi lời (có tìm kiếm full-text tiếng Việt bỏ dấu). Migration tự chạy khi container khởi động | Có trong 59 test |
| Dispatcher | `pipeline/lambdas/dispatcher/` | Nhận sự kiện IVS, cập nhật trạng thái buổi | 24 test: sự kiện trùng, sai thứ tự, bản ghi thứ hai, lỗi |
| Tách âm thanh | `pipeline/ffmpeg/` | Image Docker ffmpeg + `extract.py` | Thử với HLS giả 20 giây |
| Web | `frontend/` | React + Vite + TypeScript, tiếng Việt. Trang: đăng nhập/đăng ký, danh sách lớp, lớp, buổi học (phát, xem, chat) | 30 test, build, lint; đã xem từng màn hình |
| Script | `scripts/` | `aws-pause.sh` tắt máy để tiết kiệm, `aws-resume.sh` bật lại; `e2e_dev.py` test đầu-cuối trên AWS thật | Đã chạy thật |

Giao diện học theo các sản phẩm quen thuộc:
- **Danh sách lớp:** thẻ lớp kiểu Google Classroom.
- **Danh sách buổi:** bảng kiểu Canvas/Teams.
- **Trang đang phát:** player kèm cột chat kiểu Twitch.
- **Trang đã xử lý:** mục lục chương bên trái kiểu Khan Academy.

Xem thử không cần AWS: `cd frontend && npm ci && npm run dev:mock`.

## 5. Tài nguyên AWS đang có

| Stack | Có gì | Ghi chú |
|---|---|---|
| `SyncStream-dev-Network` | VPC `10.20.0.0/16` trên 2 AZ; subnet public, app, db; **NAT instance** `t4g.small` (rẻ hơn NAT Gateway nhiều); S3 gateway endpoint | NAT là điểm lỗi đơn đã biết, có EC2 auto recovery. Đổi từ `t4g.micro` ngày 06/11 vì AWS hết máy loại đó |
| `SyncStream-dev-Data` | RDS PostgreSQL 17 `db.t4g.micro` (bắt buộc TLS, không ra internet); bucket ghi hình; cấu hình ghi hình IVS; khóa ký token xem; log chat | Bucket và RDS giữ lại khi xóa stack |
| `SyncStream-dev-Auth` | Cognito user pool, nhóm `teacher` và `student`, app client cho web | |
| `SyncStream-dev-App` | ECS cluster, API Fargate ARM64 (1–3 task, tự co giãn theo CPU 60%), ALB nội bộ, CloudFront (`/api/*` → ALB, còn lại → web), bucket web | Chỉ CloudFront vào được ALB. Địa chỉ: `https://dq0e5fo2btoub.cloudfront.net/` |
| `SyncStream-dev-Pipeline` | Lambda `dispatcher` trong VPC, rule EventBridge, hàng đợi lỗi (DLQ), task definition ffmpeg | Giai đoạn 2 thêm state machine vào đây |

**Chi phí:**
- Chạy liên tục: khoảng 1,7 USD/ngày, chủ yếu là RDS, NAT, ALB và task API.
- Sau khi chạy `scripts/aws-pause.sh`: còn khoảng 0,7 USD/ngày.
- RDS đã dừng sẽ tự bật lại sau 7 ngày.

## 6. Kết quả test trên AWS thật (06/11/2026, sau khi deploy)

Mình chạy `scripts/e2e_dev.py` với 3 tài khoản thử (giáo viên, học sinh, người ngoài lớp; đã xóa sau khi test) và dùng ffmpeg ở máy phát thay OBS trong 148 giây. Kết quả: **38/38 đạt**.

| Nhóm | Kiểm | Kết quả |
|---|---|---|
| Web và API | `/healthz`, trang web, đường dẫn SPA (`/classes/abc` vẫn ra web) | Đạt |
| Xác thực | Không token, token giả, header debug đều bị 401; học sinh tạo lớp bị 403 | Đạt |
| Lớp và buổi | Tạo lớp, ghi danh bằng mã; học sinh không thấy mã lớp; tạo buổi kèm kênh IVS và phòng chat mất 1,0 giây | Đạt |
| Phân quyền | Học sinh lấy stream key bị 403; người ngoài lớp nhận 404 ở buổi, playback và chat token | Đạt |
| Chat | Tin học sinh tới giáo viên sau 206 ms, có tên hiển thị; giáo viên xóa tin thì học sinh nhận sự kiện; học sinh không xóa được tin | Đạt |
| **S0.03** token xem | Có token: playlist 200. Không token: 403. Token bị sửa chữ ký: 403 | Đạt |
| Trạng thái | `LIVE` sau 10 giây kể từ lúc bắt đầu phát; `ENDED` 12 giây sau khi dừng; `RECORDED` sau 129 giây (do IVS chờ 60 giây phòng giáo viên phát lại) | Đạt |
| **S0.04** bản ghi S3 | `ivs/v1/{account}/{channel}/2026/11/6/10/58/{recording_id}/`, có `events/recording-ended.json`, `media/hls/master.m3u8`, 1 rendition 720p, 15 đoạn `.ts` (khoảng 10 giây mỗi đoạn) | Đạt |
| Dispatcher | Log ghi đúng sự kiện Recording End; DLQ có 0 tin | Đạt |
| **S1.11** ffmpeg | Task Fargate tải 19 file, xuất `audio.m4a` dài 148,1 giây (khớp bản ghi), cả task mất 66 giây | Đạt |

**Chưa kiểm:**
- Đăng nhập bằng giao diện web thật, cần người thật nhập email và mật khẩu.
- Token xem đã hết hạn: cần ký bằng khóa riêng với hạn trong quá khứ, để sau.
- 3 học sinh xem cùng lúc (CP2).

Buổi thử `70951e5c-…` vẫn nằm trong RDS, kèm bản ghi S3 và `derived/…/audio.m4a`, dùng làm bằng chứng và dữ liệu thử cho giai đoạn 2. Các tài khoản thử đã xóa nên không ai thấy buổi này trên web.

## 7. Những chỗ khác với SRS

| Điểm | Lý do |
|---|---|
| Hạ tầng dùng **CDK Python**, không dùng Terraform | Gần với AWS hơn, cả nhóm viết Python. Tài liệu kiến trúc và sheet cần sửa lại chữ "Terraform" |
| Log chat ghi vào **CloudWatch Logs**, không ghi S3 | Nếu ghi S3, IVS Chat tự sửa bucket policy, và lần deploy sau CDK sẽ ghi đè làm hỏng. Cần ghi vào CHANGELOG SRS |
| API dùng **access token** của Cognito | Đúng chuẩn cho API. Tên hiển thị trong chat lấy từ Cognito, cache 5 phút |
| Xem lại (replay) **để giai đoạn 2** | API vẫn trả URL mẫu khi buổi đã ghi xong |
| **Buổi chỉ kết thúc khi giáo viên bấm** (SRS 6.1 cũ: `Stream End` → `ENDED`) | Phát thử 07/11: OBS rớt mạng làm buổi tự kết thúc, phát lại không vào được. Nay `Stream End` chỉ đánh dấu mất tín hiệu; thêm `POST /sessions/{id}/end`, bảng `session_recordings` thay `extra_recording_count`. Cần sửa SRS 6.1 và thêm việc cho reconciler: tự kết thúc buổi sau 30 phút không phát nếu giáo viên quên bấm |

## 8. Còn lại

**Cần người thật (CP2, 08/11):** 1 giáo viên và 3 học sinh vào cùng một buổi, phát OBS khoảng 10 phút, xem và chat.

**Giai đoạn 2 (9–13/11):**
- Step Functions: tách âm thanh → Transcribe → LLM → publish.
- Các Lambda `status-sync` và `reconciler`.
- Trang xem lại dùng signed cookie. Cookie phải đặt `Path` theo thư mục kênh để mở nhiều tab không bị đè.
- Bucket policy Deny ghi trên `ivs/*`.
- CI/CD.

**Ghi chú thiết kế từ lần rà soát 06/11:**
- Redrive chỉ được trong 14 ngày và dùng lại định nghĩa state machine cũ, nên cần cách chạy lại có đánh số (`ss-{id}-r2`).
- `CreateChannel` giới hạn 5 lần/giây, nên script E1 không tạo kênh thật.
- ffmpeg chỉ nên tải một rendition.

## 9. Thuật ngữ

| Từ | Nghĩa ngắn |
|---|---|
| IVS | Dịch vụ livestream của AWS: nhận luồng từ OBS, phát cho người xem, tự ghi hình ra S3 |
| HLS | Cách phát video bằng nhiều file nhỏ (`.ts`) và một danh sách phát (`.m3u8`) |
| Ingest / stream key | Địa chỉ và "mật khẩu" để OBS đẩy luồng lên kênh |
| Token xem | Chuỗi ký bằng khóa riêng, chứng minh người xem được phép xem kênh, hết hạn sau 10 phút |
| CloudFront | CDN của AWS, là cửa HTTPS duy nhất vào hệ thống |
| VPC origin | Cách CloudFront nói chuyện với ALB nằm trong mạng riêng mà không cần mở ALB ra internet |
| Fargate | Chạy container mà không cần quản lý máy chủ |
| NAT instance | Máy nhỏ cho các dịch vụ trong mạng riêng đi ra internet (gọi IVS, Cognito...) |
| EventBridge | Bus sự kiện: IVS báo "bắt đầu/dừng phát", rule chuyển tới Lambda |
| DLQ | Hàng đợi chứa sự kiện xử lý lỗi nhiều lần, để xem lại sau |
| Step Functions, Redrive | Bộ điều phối các bước pipeline; Redrive là chạy tiếp từ bước bị lỗi |
| CDK | Viết hạ tầng bằng code Python; `cdk diff` xem sẽ đổi gì, `cdk deploy` áp dụng |

## 10. Cập nhật 09–13/11/2026

### 10.1 Giai đoạn 2 (MVP)

| Phần | Đã làm |
|---|---|
| Pipeline hậu kỳ | Step Functions: tách âm thanh (child state machine ffmpeg) → Transcribe `vi-VN` → LLM tóm tắt và chia chương → publish vào RDS; `status-sync` đồng bộ trạng thái execution; reconciler mỗi 10 phút |
| Xem lại | CloudFront behavior `/ivs/*` đọc bucket ghi hình bằng OAC, cần signed cookie (RSA 2048, Path theo thư mục kênh). File wasm của IVS Player chuyển sang `/player/` vì `/ivs/*` giờ là bản ghi |
| Trang xem lại | Video, mục lục chương, tóm tắt, bản ghi lời chạy theo video; bấm chương hay đoạn thì video nhảy tới đó và cuộn về trình phát |
| Dọn tài nguyên (S2.09) | Reconciler xóa kênh IVS và phòng chat của buổi RECORDED một lần (cột `ivs_cleaned_at`); buổi đã kết thúc không còn khung chat |
| Quan sát (S2.12) | Dashboard, alarm gửi SNS `syncstream-dev-alerts` (email chờ Lead xác nhận) |
| CI/CD (S2.11) | GitHub Actions chạy test cho mọi PR; role `github-deploy` qua OIDC chỉ nhận nhánh `main` |
| NAT | Đổi sang `t3.small` (x86) vì `t4g.small` hết capacity ở ap-south-1a ngày 13/11 |

Đo trong buổi phát thật D1 (13/11, 1 giáo viên, 3 học sinh):
- NFR-02: khoảng 120 giây từ lúc dừng phát tới lúc xem lại được (phần lớn là 60 giây IVS chờ giáo viên phát lại).
- NFR-03: 7 phút 05 giây xử lý cho buổi 51 phút.
- Sự kiện trùng không làm sai trạng thái; polling khoảng 3 giây.

### 10.2 Sau MVP (13/11)

| Việc | PR | Tóm tắt |
|---|---|---|
| LLM đổi sang Bedrock | #24 | Claude Haiku 4.5 qua inference profile global cho tóm tắt; Nova 2 Lite dự phòng |
| Sửa xếp hạng tìm kiếm | #25 | Đoạn trích tô đúng từ có dấu (cấu hình `vi_unaccent`); nguyên cụm từ xếp trước |
| Tìm kiếm có LLM (FR-13) | #26 | Full-text lọc 12 đoạn ứng viên, Haiku chọn tối đa 5 khoảng thời gian và giải thích; LLM lỗi thì vẫn có đoạn khớp chữ |
| Trợ giảng AI (FR-15) | #27 | Cột phải trang xem lại; gửi vị trí đang xem, 4 lượt hỏi đáp trước và khung hình video chụp ở trình duyệt; trả lời có dẫn nguồn theo mốc thời gian |
| Modules kiểu Canvas (FR-17) | #28 | Mục học phần; trang chữ, file, đường dẫn, buổi học, bài tập; học sinh nộp chữ hoặc file, giáo viên chấm và nhận xét; bucket tài liệu riêng, URL ký sẵn 15 phút, ≤ 50 MB |

Hạ tầng thêm:
- Task API được `bedrock:InvokeModel` cho đúng model đã cấu hình.
- Bucket `syncstream-materials-{account}` (stack App, RETAIN, CORS chỉ PUT từ CloudFront); task API chỉ đụng `materials/*` và `submissions/*`.

### 10.3 Còn lại

- Playlist xem lại nối các mảnh (SRS 5.5): hiện chỉ phát mảnh đầu khi giáo viên rớt mạng quá 60 giây.
- Thực nghiệm E1–E3 và bằng chứng NFR-07 (autoscaling).
- Ảnh chụp NFR-01; thử hai alarm S2.12 sau khi xác nhận email SNS.
- Modules: ẩn/hiện mục, kéo thả, thay file của nội dung, dọn file tải lên không gắn vào đâu.
- Web: "Quên mật khẩu" và đổi mật khẩu lần đầu.
- Claude Doc (bản gốc của SRS và Kiến trúc) cần đồng bộ với các bản md trong `docs/` đã sửa ngày 13/11.
