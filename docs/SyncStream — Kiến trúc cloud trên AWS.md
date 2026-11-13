# SyncStream — Kiến trúc cloud trên AWS

Nov 2, 2026 · @dung

**Phiên bản 1.1.** SyncStream dùng dịch vụ managed cho phần khó nhất (phát video, chat, chuyển giọng nói) và tự thiết kế phần quyết định độ tin cậy: pipeline hậu kỳ chạy theo sự kiện, co giãn theo việc, chạy tiếp được sau lỗi và tự đối soát khi thiếu sự kiện. Tài liệu này triển khai [SyncStream — Đặc tả yêu cầu phần mềm (SRS)](https://claude.ai/artifact/JAERqMzGt5bQL9BY6W3sZZ); thay đổi so với v1.0 nằm ở SRS mục 10, các điểm chưa kiểm chứng ở SRS mục 9.

## 1. Kiến trúc tổng thể

Video và chat đi thẳng giữa trình duyệt, OBS và IVS, nên API chỉ cấp quyền và trả trạng thái. Phần nhóm tự thiết kế là pipeline hậu kỳ ở hàng dưới: sự kiện từ IVS qua EventBridge tới Lambda dispatcher, Step Functions điều phối 4 bước, mỗi buổi một Fargate task tách âm thanh, và reconciler chạy định kỳ để bắt các buổi bị thiếu sự kiện.

&#91;embedded content: kiến trúc SyncStream · ba luồng: trực tiếp, hậu kỳ, xem lại\]

Học sinh và giáo viên đều vào web, API và bản xem lại qua cùng một CloudFront; mũi tên "web, API, xem lại" chỉ vẽ từ giáo viên cho gọn. CloudFront đọc bản xem lại từ bucket ghi hình bằng Origin Access Control. Khối nền là VPC; NAT instance (không vẽ) nằm ở public subnet của VPC. Mọi khối còn lại là dịch vụ managed.

## 2. Luồng xử lý theo từng stage

- **Đăng nhập và tải giao diện.** Trình duyệt đăng nhập qua Cognito, nhận JWT có nhóm vai trò (`teacher`, `student`). Web tĩnh tải từ S3 qua CloudFront.
- **Tạo buổi học.** API (ECS Fargate sau ALB nội bộ) tạo một kênh IVS loại BASIC ở chế độ cần xác thực, gắn cấu hình ghi hình dùng chung của dự án, và một phòng IVS Chat; ghi buổi vào RDS kèm `channel_arn`, `chat_room_arn`, gắn tag `app=syncstream` và `session_id` lên kênh.
- **Phát trực tiếp.** Giáo viên phát bằng OBS tới địa chỉ ingest với stream key của buổi. IVS phát sự kiện bắt đầu luồng và bắt đầu ghi hình; dispatcher cập nhật `session_status = LIVE`, `recording_status = RECORDING`.
- **Xem và chat.** Học sinh xin token: API kiểm tra ghi danh, ký token xem bằng khóa riêng lưu trong Secrets Manager (hết hạn sau 10 phút) và xin token chat từ IVS Chat. Video đi thẳng từ IVS tới trình duyệt, không qua VPC.
- **Kết thúc ghi hình.** OBS rớt mạng không kết thúc buổi: buổi vẫn `LIVE`, chỉ đổi `stream_online`; rớt quá 60 giây thì IVS ghi một mảnh mới. Giáo viên bấm Kết thúc buổi học: API ngắt luồng, xóa stream key, đặt buổi `ENDED`. Khi cửa sổ kết nối lại (60 giây) hết hạn, IVS hoàn tất mảnh ghi hình cuối trên S3 và phát sự kiện `Recording End`. EventBridge gọi Lambda dispatcher: dispatcher tìm buổi theo ARN kênh, đóng mảnh trong bảng `session_recordings`; buổi đã `ENDED` và không còn mảnh mở thì lưu `recording_prefix`, đặt `recording_status = RECORDED` và khởi động execution `ss-{session_id}`. Từ đây video xem lại đã phát được.
- **Tách âm thanh.** Step Functions gọi `ecs:runTask.sync`: một Fargate task chạy ffmpeg ghép các đoạn HLS thành `derived/{session_id}/audio.m4a` rồi dừng. Step Functions chờ task dừng mới sang bước sau.
- **Chuyển giọng nói thành chữ.** Lambda `transcribe-step` (ngoài VPC) bảo đảm có job Transcribe tên `ss-{session_id}` và báo trạng thái; Step Functions chờ 30 giây giữa các lần hỏi. Khi job xong, Lambda chia kết quả thành đoạn khoảng 30 giây và ghi `transcript.json`.
- **Sinh nội dung AI.** Lambda `summarize` (ngoài VPC) gọi Claude Haiku 4.5 trên Amazon Bedrock (inference profile global, từ 13/11) một lần để lấy tóm tắt và chương, kiểm tra cấu trúc theo SRS mục 6.5 rồi ghi `summary.json`. Lớp gọi model vẫn hỗ trợ API LLM bên ngoài qua cấu hình.
- **Công bố.** Lambda `publish` (trong VPC) ghi đoạn bản ghi lời, tóm tắt, chương vào RDS trong một transaction và đặt `processing_status = READY`.
- **Xem lại và tìm kiếm.** API đặt signed cookie của CloudFront cho thư mục bản ghi của kênh, Path của cookie đặt theo thư mục đó để mở nhiều buổi ở nhiều tab không đè nhau; playlist xem lại nối mọi mảnh của buổi; trình phát đọc HLS từ S3 qua CloudFront. Trang xem lại hỏi `/status` mỗi 3 giây khi buổi chưa ở trạng thái cuối. Tìm kiếm: full-text PostgreSQL trên RDS lọc 12 đoạn ứng viên, API gọi Bedrock (Haiku 4.5) để chọn tối đa 5 khoảng thời gian liên quan; LLM lỗi thì trả đoạn khớp chữ.
- **Ask the Lecture (FR-15, Should).** API lấy các đoạn quanh vị trí đang xem và tối đa 5 đoạn full-text liên quan; không có đoạn nào thì trả lời không tìm thấy, có thì API gọi thẳng Bedrock (Haiku 4.5, kèm khung hình video nếu có) để LLM trả lời có trích mã đoạn; API gắn mốc thời gian từ RDS. Không có Lambda `ask` (đổi 13/11: một lần gọi Converse từ task API đơn giản hơn, quyền IAM chỉ cho đúng model).
- **Học phần và bài tập (FR-17, Should).** Mục, nội dung và bài nộp lưu ở RDS; file tài liệu và bài nộp ở bucket tài liệu riêng (`syncstream-materials-{account}`, stack App). Trình duyệt tải lên và tải về thẳng S3 bằng URL ký sẵn 15 phút do API cấp; API không chuyển file.

Trạng thái execution được đồng bộ về RDS bởi Lambda `status-sync` nhận sự kiện `Step Functions Execution Status Change` qua EventBridge. Reconciler chạy mỗi 10 phút bằng EventBridge Scheduler để bắt các trường hợp sự kiện đến muộn, trùng, sai thứ tự hoặc không đến (mục 7.2).

## 3. State machine hậu kỳ

State machine loại Standard, timeout toàn execution 2 giờ. **Không có Catch nào đưa execution về thành công**: bước nào hết lượt retry thì lỗi được để nổi lên, execution kết thúc ở FAILED tại đúng bước đó, nhờ vậy Redrive chạy tiếp được từ bước lỗi (trong vòng 14 ngày).

| Bước | Tích hợp | Retry | Vì sao chạy lại an toàn |
| --- | --- | --- | --- |
| `EXTRACT_AUDIO` | Bước cha gọi child state machine `extract-audio` qua `states:startExecution.sync:2`. Trong child: `ecs:runTask.sync` (Fargate 1 vCPU, 2 GB, private subnet) rồi Choice đọc `ExitCode` của container ffmpeg, khác 0 thì Fail | Trong child: RunTask bị từ chối vì thiếu tài nguyên hoặc quota Fargate: 6 lần, cách 30 giây, nhân đôi, tối đa 5 phút. Ở bước cha: child lỗi (ffmpeg thoát mã khác 0, task chết): 2 lần, cách 10 giây, nhân đôi, jitter; mỗi lần là một child mới | Ghi đè đúng `derived/{session_id}/audio.m4a`; IAM không cho task ghi vào bản ghi gốc |
| `TRANSCRIBE` | Vòng lặp: Lambda `transcribe-step` → Choice → Wait 30 giây | Job FAILED: Lambda xóa job lỗi rồi báo lỗi, retry 2 lần (mỗi lần tạo lại job) | Tên job cố định `ss-{session_id}`: job đang chạy hoặc đã xong thì dùng lại, không có thì tạo; `transcript.json` ghi đè |
| `SUMMARIZE` | Lambda `summarize`, reserved concurrency 3 | Bị nhà cung cấp giới hạn tốc độ: 6 lần, cách 20 giây, nhân đôi, tối đa 5 phút, jitter. Lambda bị throttle: 6 lần. JSON sai cấu trúc: 2 lần | Chỉ đọc `transcript.json`, ghi đè `summary.json` |
| `PUBLISH` | Lambda `publish` trong VPC | Lỗi kết nối RDS: 3 lần | Một transaction: xóa rồi chèn lại toàn bộ đoạn và chương của buổi; cập nhật trạng thái kèm điều kiện |

`EXTRACT_AUDIO` được tách thành child state machine vì `runTask.sync` có thể coi task đã dừng là xong, kể cả khi ffmpeg thoát với mã lỗi, nên phải đọc `ExitCode` của container. Nếu bước kiểm tra nằm ngay trong state machine cha, lỗi sẽ nằm ở bước kiểm tra và Redrive chỉ chạy lại bước kiểm tra, không chạy lại ffmpeg. Gói RunTask và bước kiểm tra vào child thì lỗi nổi lên ở bước gọi child của state machine cha; retry và Redrive ở đó đều khởi động một child mới (child không đặt tên cố định), tức là chạy lại ffmpeg. Hành vi này phải xác nhận bằng spike ở SRS mục 9, điểm 7 trước khi viết pipeline thật.

Vòng lặp `TRANSCRIBE` được thiết kế để Redrive đúng: khi bước lỗi hết lượt, execution dừng ở chính Lambda `transcribe-step`; Redrive gọi lại Lambda đó, Lambda thấy không còn job nên tạo job mới và vòng lặp tiếp tục.

## 4. Quyết định kiến trúc

Cột "Đã loại" và "Lý do" là câu trả lời khi bị hỏi "tại sao không dùng X".

| # | Quyết định | Chọn | Đã loại | Lý do | Liên quan |
| --- | --- | --- | --- | --- | --- |
| 1 | Phát trực tiếp | Amazon IVS low-latency, kênh BASIC | Tự dựng RTMP trên EC2; MediaLive + MediaPackage; IVS Real-Time | IVS tự phân phối video và ghi hình ra S3; tự dựng thì độ trễ cao và phải tự scale; MediaLive đắt và phức tạp; Real-Time tính theo người tham gia, thừa vì chỉ giáo viên phát. BASIC không chuyển mã nhiều mức nên rẻ hơn | NFR-01, NFR-16 |
| 2 | Kênh phát | Một kênh mỗi buổi, backend tạo và xóa | Một kênh mỗi lớp dùng lại | Kênh, sự kiện, bản ghi và quyền xem ánh xạ thẳng với `session_id`; signed cookie giới hạn theo thư mục của kênh. Đánh đổi: thêm lệnh tạo và xóa kênh, cần dọn kênh mồ côi | FR-04, NFR-09, NFR-12 |
| 3 | Chat | Amazon IVS Chat | Tự viết chat trên WebSocket của API; AppSync | Có sẵn token theo quyền, xóa tin, ngắt kết nối và ghi log ra S3; API không gánh tải chat | FR-07 |
| 4 | Chuyển giọng nói | Amazon Transcribe batch, `vi-VN` | Whisper tự chạy; Transcribe streaming | Tự chạy cần GPU và tự vận hành; streaming phải giữ luồng âm thanh liên tục, không cần vì không còn tóm tắt cuốn chiếu | FR-10, NFR-03 |
| 5 | Sinh nội dung AI | Amazon Bedrock, Claude Haiku 4.5 qua inference profile global (từ 13/11; trước đó API LLM bên ngoài), gọi từ Lambda ngoài VPC; một lần gọi cho cả tóm tắt và chương. Tìm kiếm và hỏi đáp gọi cùng model từ task API | API LLM bên ngoài; tự chạy model | Bedrock bị quota 0 cho mọi model (2/11), AWS Support gỡ ngày 13/11. Lambda giữ một lớp gọi model dùng chung nên đổi nhà cung cấp bằng cấu hình; chỉ gửi văn bản; một lần gọi giảm nguy cơ bị giới hạn tốc độ | FR-11, NFR-04 |
| 6 | Điều phối pipeline | Step Functions Standard, chạy tiếp bằng Redrive | Chuỗi Lambda và SQS tự nối; tự xây `start_step` | Retry, chờ job dài, lịch sử từng bước và Redrive có sẵn; tên execution duy nhất chặn xử lý trùng | FR-14, NFR-08, NFR-09 |
| 7 | Tách âm thanh | Fargate task chạy theo việc qua `ecs:runTask.sync` | ECS service tự poll SQS và scale theo hàng đợi; Lambda; MediaConvert | Mỗi việc một task, chạy xong tự dừng: không cần hàng đợi, task token, heartbeat hay scaling policy. Lambda có thể thiếu thời gian và bộ nhớ tạm với buổi 60 phút; MediaConvert thêm một dịch vụ tính phí | NFR-04, NFR-06 |
| 8 | Nhận sự kiện | EventBridge gọi thẳng Lambda dispatcher, có DLQ và retry; reconciler định kỳ | SQS `session-ended` đứng giữa | Một hàng đợi không bù được trường hợp sự kiện không đến; reconciler bù cả trường hợp đó, còn retry và DLQ của EventBridge và Lambda đủ cho lỗi tạm thời | NFR-09, NFR-10 |
| 9 | Cơ sở dữ liệu và tìm kiếm | RDS PostgreSQL, full-text với cấu hình `simple` và `unaccent` | DynamoDB + OpenSearch | Dữ liệu có quan hệ (lớp, ghi danh, buổi); full-text có sẵn nên không thêm dịch vụ; OpenSearch có phí tối thiểu vượt ngân sách | FR-13, FR-15 |
| 10 | Cập nhật trạng thái | Polling `/status` mỗi 3 giây | WebSocket + `LISTEN/NOTIFY`; API Gateway WebSocket; Redis | Trạng thái đổi vài lần mỗi buổi; polling đủ cho p95 ≤ 5 giây, không cần kết nối dài | NFR-11 |
| 11 | Nơi chạy API | ECS Fargate sau ALB nội bộ, 1–3 task | Lambda + API Gateway; EC2 Auto Scaling Group | Dùng chung image và cách triển khai với task ffmpeg; không quản lý máy; target tracking theo CPU là bài toán autoscaling của khóa học | NFR-07 |
| 12 | Phát bản xem lại | CloudFront + S3 (OAC) + signed cookie theo thư mục của kênh | Presigned URL của S3 | HLS gồm hàng trăm file đoạn, không ký được từng URL; một cookie cho cả thư mục | FR-09, NFR-12 |
| 13 | Đường vào API | CloudFront → ALB nội bộ qua VPC origin | ALB public | ALB không có endpoint công khai. Hạn chế: đoạn CloudFront → ALB là HTTP vì chưa có tên miền để cấp chứng chỉ, báo cáo ghi rõ | NFR-13 |
| 14 | Đường ra internet cho private subnet | Một NAT instance t3.small (x86, AL2023) + S3 gateway endpoint (t4g.micro rồi t4g.small hết capacity ở ap-south-1a ngày 6/11 và 13/11) | NAT Gateway; interface endpoint cho từng dịch vụ | NAT Gateway và interface endpoint tính phí theo giờ; Lambda không cần private resource được đặt ngoài VPC để giảm phụ thuộc vào NAT | NFR-16 |
| 15 | Hạ tầng và triển khai | AWS CDK Python (5 stack: Network, Data, Auth, App, Pipeline); GitHub Actions đăng nhập AWS qua OIDC | Click tay; Terraform; access key của IAM user | cdk diff đọc được trước khi deploy, CloudFormation tự rollback, cả nhóm viết Python, dựng lại được (đổi từ Terraform ngày 5/11); OIDC không lưu key lâu dài | NFR-17 |

**Dịch vụ đã học được dùng:** VPC, EC2 (NAT instance), ECS (Fargate), ELB, Auto Scaling (target tracking cho ECS service API), Lambda, RDS, S3, CloudFront, IAM, CloudWatch. **Dịch vụ bổ sung ngoài chương trình, mỗi dịch vụ có một vai trò riêng:** IVS và IVS Chat (phát và chat), Transcribe (bản ghi lời), Step Functions (điều phối và Redrive), EventBridge và EventBridge Scheduler (sự kiện và reconciler), Cognito (đăng nhập), Secrets Manager (khóa ký và API key), SQS (chỉ làm DLQ), SNS (cảnh báo), ECR (image). Danh sách đã học dựa trên 10 module bài giảng, cần đối chiếu lại trước khi đưa vào báo cáo.

## 5. Mạng và bảo mật

### 5.1 VPC và subnet

VPC `10.0.0.0/16` trải 2 AZ để ALB hợp lệ và task API, task ffmpeg được rải; RDS chạy một AZ.

| Loại subnet | Đặt gì | Ra internet |
| --- | --- | --- |
| Public | NAT instance | Trực tiếp qua Internet Gateway |
| Private app | ALB nội bộ, task API, task ffmpeg, Lambda cần RDS (`dispatcher`, `publish`, `status-sync`, `reconciler`) | Qua NAT instance; S3 qua gateway endpoint |
| Private data | RDS PostgreSQL | Không có |

NAT instance: Amazon Linux, tắt source/destination check, bật IP forwarding và masquerade; route `0.0.0.0/0` của cả hai private app subnet trỏ về ENI của NAT. Alarm status check của EC2 kích hoạt auto recovery, giữ nguyên ENI và route. Đây là điểm lỗi đơn đã biết: khi NAT hỏng, API không gọi được IVS, Cognito, Secrets Manager và Step Functions; video trực tiếp, chat và bản xem lại đã cấp cookie vẫn chạy.

Lambda `transcribe-step`, `summarize` nằm ngoài VPC vì không cần tài nguyên private; chúng gọi S3, Transcribe, Secrets Manager và Bedrock qua endpoint công khai. Task API gọi Bedrock và bucket tài liệu qua NAT (S3 qua gateway endpoint).

### 5.2 Security group

| Security group | Nhận vào từ | Cổng |
| --- | --- | --- |
| `sg-alb` | Prefix list của CloudFront VPC origin | 80 |
| `sg-api` | `sg-alb` | Cổng ứng dụng |
| `sg-ffmpeg`, `sg-lambda-vpc` | Không nhận gì | — |
| `sg-rds` | `sg-api`, `sg-lambda-vpc` | 5432 |
| `sg-nat` | CIDR của các private app subnet | 80, 443 |

### 5.3 IAM role theo quyền tối thiểu

| Role | Được phép | Không được phép (dùng để demo AccessDenied) |
| --- | --- | --- |
| `api-task` | Tạo, xóa kênh IVS và stream key, ngắt luồng (StopStream) khi giáo viên kết thúc buổi có tag `app=syncstream`; tạo, xóa phòng và token IVS Chat; đọc khóa ký token xem và khóa ký cookie; `bedrock:InvokeModel` chỉ cho model trong `LLM_MODEL` qua inference profile (tìm kiếm, hỏi đáp); `s3:PutObject`, `GetObject`, `DeleteObject` chỉ trên `materials/*`, `submissions/*` của bucket tài liệu (ký URL tải lên, tải về) | Đọc hoặc xóa object trong bucket ghi hình; Step Functions ngoài StartExecution |
| `dispatcher-lambda` | Khởi động execution của đúng state machine | Mọi quyền S3; IVS |
| `state-machine` | Khởi động và theo dõi child state machine extract-audio, kèm quyền tạo rule EventBridge do Step Functions quản lý mà các tích hợp .sync cần; child chạy đúng task definition ffmpeg và `iam:PassRole` cho role của task đó; gọi các Lambda của pipeline | Đọc API key LLM; S3 |
| `ffmpeg-task` | Đọc `ivs/*`; ghi `derived/*/audio.m4a` | Ghi hoặc xóa `ivs/*` |
| `transcribe-lambda` | Tạo, đọc, xóa job Transcribe tên `ss-*`; đọc `derived/*/audio.m4a`; ghi `derived/*/transcribe.json`, `transcript.json` | Đọc bản ghi gốc |
| `summarize-lambda` | Đọc `derived/*/transcript.json`, ghi `derived/*/summary.json`; `bedrock:InvokeModel` cho đúng model đã cấu hình; đọc đúng secret API key LLM (khi dùng nhà cung cấp ngoài) | Đọc secret khác; đọc bản ghi gốc |
| `publish-lambda` | Đọc `derived/*/transcript.json`, `summary.json`; đọc secret kết nối RDS | Ghi S3 |
| `status-sync-lambda`, `reconciler-lambda` | `states:DescribeExecution`, `GetExecutionHistory` (reconciler thêm `StartExecution`); đọc danh sách object `ivs/*` (reconciler); IVS `GetStream`, `ListChannels`, `ListTagsForResource`, `DeleteChannel` và IVS Chat `DeleteRoom` (reconciler) | Ghi S3 |
| `github-deploy` | Đẩy image lên ECR, cập nhật ECS service và task definition, cập nhật code Lambda. Chỉ nhận qua OIDC từ repo của nhóm, nhánh `main` | Sửa IAM; xóa tài nguyên dữ liệu |

Bucket policy của bucket ghi hình có một lệnh Deny `s3:PutObject` và `s3:DeleteObject` trên `ivs/*` cho mọi principal, trừ service-linked role `AWSServiceRoleForIVSRecordToS3` mà IVS dùng để ghi (loại trừ bằng điều kiện `aws:PrincipalArn`), để bản ghi gốc không bị sửa kể cả khi một role bị cấp thừa quyền. Deny sai sẽ làm IVS không ghi được bản ghi, nên thứ tự triển khai là: ghi hình thử thành công khi chưa có lệnh Deny, lấy ARN chính xác của role trong IAM, thêm Deny rồi ghi hình thử lại (SRS mục 9, điểm 13).

### 5.4 Quyền xem nội dung và mã hóa

- **Trực tiếp:** kênh IVS đặt chế độ cần xác thực; cặp khóa phát lại được import vào IVS, khóa riêng nằm trong Secrets Manager. API chỉ ký token cho thành viên lớp, hết hạn sau 10 phút. Stream key chỉ trả cho giáo viên của lớp. Không có phương án dự phòng bằng kênh công khai.
- **Xem lại:** bucket ghi hình chặn mọi truy cập công khai, chỉ CloudFront đọc được qua Origin Access Control. Behavior `/ivs/*` yêu cầu trusted key group; API đặt signed cookie có policy giới hạn đúng `ivs/v1/{account_id}/{channel_id}/*` của buổi, hết hạn sau 2 giờ; thuộc tính Path của cookie đặt đúng thư mục đó.
- **Tài liệu và bài nộp (FR-17):** bucket tài liệu chặn mọi truy cập công khai, chỉ HTTPS, CORS chỉ cho PUT từ domain CloudFront. API cấp URL ký sẵn 15 phút; URL tải lên ký cả Content-Type và Content-Length nên không vượt được 50 MB. API chỉ chấp nhận key nằm dưới `materials/{class_id}/` hoặc `submissions/{class_id}/{item_id}/{user_sub}/` của người gọi. Bucket đặt ở stack App (CORS cần domain CloudFront), RETAIN.
- **Mã hóa:** client ↔ CloudFront qua HTTPS với chứng chỉ mặc định của CloudFront; S3 mã hóa SSE-S3; RDS mã hóa lưu trữ bằng key do AWS quản lý và bắt buộc TLS. Đoạn CloudFront → ALB là HTTP trong mạng AWS (quyết định 13).
- **Bí mật:** API key LLM, khóa ký token xem, khóa ký cookie và thông tin kết nối RDS nằm trong Secrets Manager; không có bí mật trong repo hay biến môi trường dạng văn bản.

### 5.5 Hạ tầng tĩnh và tài nguyên động

| Loại | Gồm | Ai quản lý |
| --- | --- | --- |
| Hạ tầng tĩnh | VPC, NAT, ALB, CloudFront, S3, RDS, ECS cluster, service và task definition, Lambda, state machine, rule EventBridge, lịch Scheduler, IAM, Cognito, cấu hình ghi hình IVS, cặp khóa phát lại, cấu hình log chat, SNS, alarm, dashboard, Budget | AWS CDK |
| Tài nguyên động | Kênh IVS, stream key, phòng chat của từng buổi | Backend tạo khi tạo buổi; reconciler xóa kênh và phòng chat một lần sau khi buổi `RECORDED` (đánh dấu `ivs_cleaned_at`, tối đa 20 buổi mỗi lần chạy, không tính vào `ReconcilerFixes`) và xóa kênh mồ côi có tag `app=syncstream` |

Xóa kênh không xóa bản ghi trên S3. Kiểm thử tái tạo hạ tầng (NFR-17) chỉ chạy `cdk deploy` và `cdk destroy` trên một stage disposable riêng (tag `stage=test`), không bao giờ trên môi trường có dữ liệu thật.

## 6. Co giãn và xử lý đợt cuối tiết

Đợt cuối tiết có hai điểm nghẽn: sức tính để tách âm thanh (giải bằng một Fargate task cho mỗi việc) và giới hạn tốc độ của Transcribe và API LLM (giải bằng giới hạn song song và retry có giãn cách). Mọi con số dưới đây là khởi điểm, chỉnh sau lần đo ngày 15/11.

| Thành phần | Cách co giãn | Giới hạn | Ghi chú |
| --- | --- | --- | --- |
| Tách âm thanh | Mỗi execution chạy một Fargate task khi tới bước, task tự dừng khi xong; 0 task khi không có việc | Quota Fargate On-Demand vCPU của tài khoản (SRS mục 9, điểm 6) | Đây là co giãn theo nhu cầu tác vụ, không phải ECS Service Auto Scaling; vượt quota thì RunTask bị từ chối và Step Functions retry |
| API (ECS service) | Target tracking CPU 60% | 1–3 task | Video không đi qua API nên API chỉ gánh token, polling và tìm kiếm; 200 người polling mỗi 3 giây khoảng 67 request/giây |
| Lambda `summarize` | Reserved concurrency 3 | 3 lần gọi LLM song song | Chặn trần để không vượt giới hạn của gói LLM; Step Functions retry khi bị throttle |
| Lambda `ask` | Reserved concurrency 5 | 5 câu hỏi song song | Tách khỏi `summarize` để hỏi đáp không chặn pipeline |
| Transcribe | Theo quota job đồng thời của tài khoản | Kiểm tra ngày đầu | Job vượt quota chờ trong hàng đợi của Transcribe hoặc bị từ chối và retry |
| Phát video và chat | IVS tự lo | — | Không cần làm nóng trước giờ học |
| RDS | db.t4g.micro, không tự scale | — | Mỗi buổi vài chục lần ghi; polling chỉ đọc theo khóa chính |

E1 (SRS mục 8.1) đo trực tiếp các con số này: số task đồng thời theo thời gian, thời gian từng bước, p50 và p95 tổng thời gian, số retry và throttle. Báo cáo chỉ đưa số đo được, không đưa ước tính.

## 7. Chịu lỗi và phục hồi

Nguyên tắc: bản ghi gốc trên S3 không bao giờ bị sửa, mọi thứ trong `derived/` và RDS tạo lại được từ nó. Sự cố ở pipeline chỉ làm chậm nội dung AI, không làm mất buổi đã ghi, và video xem lại vẫn dùng được trong lúc chờ. Hệ thống không khôi phục được phần video mà IVS chưa ghi.

### 7.1 Các tình huống lỗi

| Sự cố | Hệ thống phản ứng | Kiểm chứng |
| --- | --- | --- |
| Sự kiện kết thúc ghi hình đến hai lần, hoặc reconciler khởi động buổi đã có execution | `StartExecution` với tên `ss-{session_id}` trả execution đang chạy hoặc báo `ExecutionAlreadyExists`; dispatcher và reconciler coi là đã xử lý, không tự Redrive. Redrive chỉ trong 14 ngày và dùng định nghĩa state machine cũ; ngoài đó chạy execution mới `ss-{session_id}-r{n}` | E2(b) |
| Sự kiện đến sai thứ tự | Mỗi cột trạng thái chỉ tiến; sự kiện tín hiệu cũ hơn `stream_state_at` bị bỏ qua; `Recording Start` đến sau `Recording End` không mở lại mảnh đã đóng. `Stream End` không kết thúc buổi (OBS rớt mạng vẫn `LIVE`); chỉ giáo viên hoặc reconciler đặt `ENDED` | E2(b) |
| Dispatcher lỗi tạm thời | Lambda gọi lại 2 lần; vẫn lỗi thì sự kiện vào DLQ (SQS), alarm báo; EventBridge tự retry khi không gọi được Lambda và cũng đẩy vào DLQ | Đẩy sự kiện sai định dạng |
| Không nhận được sự kiện IVS | Reconciler phát hiện buổi kẹt và xử lý (mục 7.2) | E2(c) |
| ffmpeg lỗi hoặc task chết giữa chừng | `runTask.sync` lỗi hoặc ffmpeg thoát mã khác 0 làm child execution lỗi; bước cha retry bằng một child mới, tức chạy lại ffmpeg; hết lượt thì execution FAILED tại `EXTRACT_AUDIO` | E2(a) |
| Vượt quota Fargate khi đợt cuối tiết | RunTask bị từ chối, retry có giãn cách tối đa 5 phút | E1 |
| Job Transcribe FAILED | Lambda xóa job và báo lỗi, retry tạo lại job; hết lượt thì FAILED tại `TRANSCRIBE` | E2(a) |
| API LLM giới hạn tốc độ, lỗi mạng hoặc key sai | Retry có giãn cách và jitter; key sai thì hết lượt và FAILED tại `SUMMARIZE` | E2(a): thay key bằng key sai rồi trả lại |
| Model trả JSON sai cấu trúc | Lambda kiểm tra, báo lỗi để Step Functions gọi lại; hết lượt thì FAILED | Ép prompt trả sai có chủ đích |
| Execution FAILED | `status-sync` đặt `processing_status = FAILED`, lưu `failed_step` và lỗi; SNS gửi email; sửa nguyên nhân rồi Redrive trên console, execution chạy tiếp từ bước lỗi | E2(a) |
| IVS báo lỗi ghi hình | `recording_status = RECORDING_FAILED`, cảnh báo; không chạy pipeline | Kiểm tra bằng sự kiện giả lập ở môi trường test |
| Task API chết | ALB loại task hỏng, ECS thay task mới; client polling tự lấy lại trạng thái | E2(d) |
| NAT instance hỏng | Auto recovery của EC2; trong lúc đó API không gọi được dịch vụ AWS, video và chat không bị ảnh hưởng | Điểm lỗi đơn đã biết, ghi trong báo cáo |

### 7.2 Reconciler

Lambda `reconciler` chạy mỗi 10 phút bằng EventBridge Scheduler, mỗi lần kiểm tra bốn trường hợp:

1. Buổi chưa có bản ghi hoàn tất (`recording_status` là `NONE` hoặc `RECORDING`), đã quá giờ dự kiến 15 phút hoặc đã `ENDED` quá 10 phút, tạo trong 48 giờ qua → liệt kê `ivs/v1/{account_id}/{channel_id}/` trên S3 theo ID kênh của buổi, tìm mọi `events/recording-ended.json`. Có thì thêm các mảnh vào `session_recordings`; nếu buổi đã `ENDED` (do giáo viên hoặc trường hợp 2) và không còn mảnh mở thì chốt `RECORDED` (nhảy qua các bước bị thiếu sự kiện) rồi khởi động execution. Đây là trường hợp mọi rule bị tắt từ trước khi phát và buổi vẫn ở `SCHEDULED` (E2c).
2. Buổi ở trường hợp 1 mà chưa có bản ghi hoàn tất → gọi IVS `GetStream`: đang phát thì đặt `LIVE`; buổi `LIVE` mà không có luồng liên tục 30 phút (giáo viên quên bấm kết thúc) thì kết thúc buổi như API: đặt `ENDED`, xóa stream key; đã `ENDED` quá 30 phút mà vẫn không có `recording-ended.json` thì cảnh báo khả năng ghi hình lỗi.
3. Buổi `RECORDED` mà `processing_status` vẫn `NOT_STARTED` quá 5 phút → khởi động execution (tên cố định nên không trùng).
4. Buổi `PROCESSING` mà execution đã kết thúc theo `DescribeExecution` → đồng bộ `READY` hoặc `FAILED` (bù sự kiện trạng thái bị lỡ).

Kênh mồ côi chỉ bị xóa sau khi reconciler đã quét S3 cho buổi đó, để không mất dấu nối giữa buổi và bản ghi. Xóa kênh cũng không xóa bản ghi trên S3.

Mỗi lần reconciler sửa một buổi, nó ghi log và tăng một custom metric để dashboard và E2 thấy được.

## 8. Quan sát

Một dashboard CloudWatch kể được câu chuyện của E1 và E2: các buổi kết thúc dồn lại, số task tăng rồi về 0, từng buổi lần lượt READY; một buổi lỗi, cảnh báo, Redrive, READY.

| Nhóm | Metric | Nguồn | Dùng cho |
| --- | --- | --- | --- |
| Pipeline | Execution started, succeeded, failed, redriven; thời gian từng bước và tổng thời gian | Step Functions; lịch sử execution | NFR-03, NFR-04, NFR-08 |
| Tách âm thanh | Số task ffmpeg đang chạy theo thời gian | Rule EventBridge `ECS Task State Change` đẩy vào CloudWatch Logs, đếm bằng Logs Insights | NFR-06, E1 |
| Giới hạn tốc độ | Số lần LLM trả lỗi giới hạn; throttle của Lambda; retry vì quota Fargate | Lambda ghi log dạng Embedded Metric Format; metric Lambda | NFR-04 |
| Sự kiện | Số sự kiện vào DLQ; số buổi reconciler phải sửa | SQS; custom metric | NFR-10 |
| API | p95 thời gian phản hồi, tỉ lệ 5xx, số task | ALB, ECS | NFR-07, NFR-11 |
| Dữ liệu | CPU, số kết nối RDS | RDS | Tinh chỉnh |

**Cảnh báo qua email (SNS):** execution FAILED; DLQ khác 0; reconciler sửa ít nhất một buổi; `RECORDING_FAILED` hoặc có bản ghi thêm; 5xx trên 1% trong 5 phút; status check của NAT lỗi; Budget vượt 50, 100, 150 USD.

**Log:** mọi thành phần ghi log JSON vào CloudWatch Logs, giữ 7 ngày, mỗi dòng có `session_id` và `execution_arn` để truy một buổi qua toàn bộ pipeline bằng một truy vấn Logs Insights.

## 9. Chi phí

Đơn giá đánh dấu "Pricing API" được lấy từ AWS Pricing API cho `us-east-1` ngày 2/11/2026; đơn giá còn lại chưa xác minh, phải tra lại trên trang giá trước khi đưa vào báo cáo (SRS mục 9, điểm 8). Ước tính tính cho 3/11–20/11 (432 giờ), giả sử hạ tầng luôn bật; số thật sẽ thấp hơn nếu tắt API và RDS khi không làm. **Đây là ước tính, chưa phải số đã kiểm chứng**; báo cáo dùng số trong Cost Explorer và trang billing của nhà cung cấp LLM.

| Thành phần | Đơn giá | Nguồn | Giả định sử dụng | Ước tính (USD) |
| --- | --- | --- | --- | --- |
| ALB | 0,0225 USD/giờ + 0,008 USD/LCU-giờ | Pricing API | 432 giờ, tải thấp | \~10 |
| API Fargate | 0,04048 USD/vCPU-giờ, 0,004445 USD/GB-giờ | Pricing API | 1 task 0,5 vCPU, 1 GB, 432 giờ | \~11 |
| Task ffmpeg | Như trên | Pricing API | \~150 lần × 5 phút, 1 vCPU, 2 GB | \~1 |
| NAT instance | t4g.small từ 6/11 (gấp đôi t4g.micro 0,0084 USD/giờ), t3.small từ 13/11 (chưa xác minh giá) | Pricing API | 432 giờ; cộng IPv4 công khai và EBS (chưa xác minh) | \~6–9 |
| RDS | db.t4g.micro PostgreSQL Single-AZ 0,016 USD/giờ | Pricing API | 432 giờ; cộng 20 GB lưu trữ (chưa xác minh) | \~8 |
| Transcribe | 0,0001 USD/giây âm thanh | Pricing API (đối chiếu trang giá vì thấp hơn mức thường thấy) | \~1.200 phút (E1 hai lượt, 5 bài mẫu 60 phút, dev) | \~7 |
| IVS | Input BASIC 0,20 USD/giờ; xem HD ở Đông Nam Á 0,092 USD/giờ người xem | Pricing API | 15 giờ phát; \~80 giờ người xem | \~10 |
| IVS Chat | 0,00056 USD/tin nhắn gửi | Pricing API | \~5.000 tin | \~3 |
| Step Functions | 0,000025 USD/chuyển trạng thái | Pricing API | \~200 execution × \~100 chuyển trạng thái (vòng chờ Transcribe) | \~1 |
| Khác | S3, CloudFront, CloudWatch, Secrets Manager, ECR, Lambda, SQS, SNS | Chưa xác minh | Dung lượng nhỏ, log giữ 7 ngày | \~9 |
| Môi trường disposable | Như trên | — | 2 lượt apply và destroy, mỗi lượt vài giờ | \~2 |
| **Tổng AWS** |  |  |  | **\~68** |
| LLM (Bedrock, Claude Haiku 4.5 từ 13/11) | Theo bảng giá Bedrock | Chưa xác minh | \~200 lần tóm tắt × \~25.000 token; tìm kiếm \~5.000 token mỗi lần (có cache 10 phút); hỏi đáp \~3.000 token, thêm \~800 token nếu có khung hình | **≤ 5** |
| **Tổng dự kiến** |  |  |  | **\~73, dưới mục tiêu 150** |

Nếu đơn giá Transcribe thực tế là 0,024 USD/phút, phần Transcribe tăng khoảng 22 USD; tổng vẫn dưới 150 USD.

**Chi phí mỗi giờ học (NFR-16)** = giá input IVS mỗi giờ + giá xem mỗi giờ × số người xem + giá Transcribe mỗi giờ + chi phí task ffmpeg + chi phí LLM mỗi buổi + phần hạ tầng cố định chia theo số giờ học. Báo cáo tính bằng số phút thực tế ghi trong RDS và đơn giá đã xác minh.

## 10. Phân công và kế hoạch đến 20/11

Kế hoạch nhắm nộp báo cáo, video và slide ngày 20/11, giữ 21–25/11 làm dự phòng vì chưa biết chính xác ngày bảo vệ.

### 10.1 Ai sở hữu phần nào

| Vai | Sở hữu | Ranh giới |
| --- | --- | --- |
| Lead | State machine, task ffmpeg, Lambda `transcribe-step`, `summarize`, `publish`, `status-sync`, `reconciler`; prompt và kiểm tra JSON; hợp đồng dữ liệu; script E1, E2; bảng chấm NFR-18; ghép báo cáo | Nêu quyền IAM và metric cần có, Cloud Infra cài đặt |
| Cloud Infra | Toàn bộ hạ tầng CDK (mục 5.5); NAT instance; CI/CD; dashboard, alarm, Budget; môi trường disposable; thử nghiệm E3 phần mạng và IAM | Không sửa code ứng dụng |
| Backend | API: lớp, buổi học, tạo và xóa kênh IVS và phòng chat, ký token xem và signed cookie, `/status`, tìm kiếm, Ask the Lecture và Lambda `ask`; schema RDS; Lambda `dispatcher` | Không sửa state machine; đổi hợp đồng dữ liệu phải qua Lead |
| Frontend | Trang phát (hướng dẫn OBS), trang xem và chat, trang xem lại có chương, bản ghi lời chạy theo video, tìm kiếm, hỏi đáp; polling trạng thái; biểu đồ số liệu cho báo cáo; slide; dựng video demo | Gọi API theo spec OpenAPI của Backend, làm trước với API giả |

### 10.2 Các mốc

| Thời gian | Mục tiêu | Cổng nghiệm thu |
| --- | --- | --- |
| 2–3/11 | Kiểm chứng điểm 1–8 ở SRS mục 9; cấp quyền tài khoản; repo; spec OpenAPI | Mỗi điểm có kết luận và phương án đã chọn nếu sai |
| 4–8/11 | Luồng trực tiếp trên AWS: tạo lớp và buổi, kênh theo buổi, phát OBS, xem bằng token, chat; CDK nền; chạy tay đủ 4 bước trên một bản ghi | Phát một buổi 10 phút cho 3 học sinh xem và chat; có bản ghi trên S3 |
| 9–13/11 | Pipeline tự động đủ 4 bước, status-sync và reconciler; trang xem lại; tìm kiếm; CI/CD | Kịch bản D1 chạy trọn vẹn (MVP) |
| 14–17/11 | Ask the Lecture (Should); thực nghiệm E1, E2, E3 (lần đầu 15/11, chính thức 17/11); bảng chấm NFR-18 | Có số liệu và bằng chứng cho E1–E3 và NFR-18 |
| 18–20/11 | Chốt code; quay video cài đặt, cấu hình, test; viết báo cáo; slide | Nộp báo cáo PDF, video và slide ngày 20/11 |
| 21–25/11 | Dự phòng; in báo cáo bản cứng; tập thuyết trình | — |

Trễ hạn thì cắt phạm vi theo thứ tự Could → Should, không dời ngày nộp. Không cắt pipeline tự động, reconciler và thực nghiệm E1, E2, vì đây là phần giải pháp cloud được chấm nhiều nhất.
