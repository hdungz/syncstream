# SyncStream – Nền tảng livestream lớp học và hậu kỳ bài giảng tự động trên AWS

**Bản thảo ngày 28/11/2026.** Phạm vi triển khai được mô tả theo mã nguồn tại commit `1a305f2` trên nhánh `s3.08-chat-luong-thich-ung`. Kết quả thực nghiệm ghi theo phiên bản và ngày chạy tương ứng. Môi trường đồ án đặt tại `ap-south-1` (Mumbai).

## Tóm tắt

SyncStream cho phép giảng viên phát trực tiếp, sinh viên đã ghi danh xem và chat. Sau buổi học, hệ thống tạo bản xem lại có bản ghi lời tiếng Việt, tóm tắt, chương và tìm kiếm theo mốc thời gian. Ba yêu cầu cloud chi phối thiết kế là hấp thụ tải hậu kỳ dồn vào cuối tiết, khôi phục tiến trình khi lỗi hoặc thiếu sự kiện, và giới hạn quyền truy cập vào nội dung. [SRS mục 1, 4 và 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

Hai lượt E1 theo lịch rải và một lượt dồn đều hoàn thành 20/20 execution. Trong lượt dồn, số Fargate task tách âm thanh tăng tới 20 rồi về 0. E2 ghi nhận một execution lỗi tách âm thanh được Redrive tới `READY` và một buổi thiếu sự kiện được reconciler khởi động pipeline. E3 xác nhận kiểm soát truy cập live, replay và mạng RDS, còn một đối chứng quyền Transcribe chưa khớp trong IAM Policy Simulator. API đã giảm mạnh tỉ lệ lỗi ở 400 người dùng ảo sau khi sửa pool và cấu hình co giãn. Kịch bản 800 người xem vẫn là dự báo tải. [Số liệu tải và chi phí, mục 3–4](luu-luong-va-chi-phi.md) · [Kết quả E2](../scripts/out/e2-log.jsonl) · [Kết quả E3](../scripts/out/e3-results.json)

## Chương 1. Tổng quan đề tài và yêu cầu

### 1.1 Bối cảnh và bài toán

Một buổi học trực tuyến có hai nhu cầu khác nhau. Trong giờ học, giảng viên cần phát hình, âm thanh và tương tác với sinh viên. Sau giờ học, sinh viên cần tìm lại đúng phần giải thích một chủ đề trong bản ghi kéo dài cả tiết. SyncStream nối hai nhu cầu bằng vòng đời buổi học. Khi phiên phát kết thúc và bản ghi đã được chốt, hệ thống tự tách âm thanh, tạo bản ghi lời tiếng Việt, chia chương và tìm kiếm theo mốc thời gian. [SRS mục 1 và 5](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

Tải cloud cũng thay đổi theo vòng đời đó. Đầu tiết, sinh viên vào xem gần nhau tạo tải cấp token và đọc trạng thái. Trong giờ học, lưu lượng chính là phát video và chat. Cuối tiết, các lớp có thể kết thúc gần đồng thời và tạo một đợt công việc hậu kỳ ngắn. Khi xử lý bản ghi bị lỗi, nhóm vận hành cần biết bước nào lỗi và tiếp tục từ bước đó. [SRS mục 4 và 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Giả định tải](luu-luong-va-chi-phi.md)

### 1.2 Mục tiêu và phạm vi

| Vai trò | Thao tác chính |
| --- | --- |
| Giảng viên | Tạo lớp, tạo và kết thúc buổi học, phát qua OBS hoặc trình duyệt, điều phối chat và quản lý học phần. |
| Sinh viên | Ghi danh bằng mã lớp, xem và chat trong buổi học, xem lại theo chương hoặc mốc bản ghi lời, tìm kiếm và hỏi trợ giảng. |
| Người vận hành | Theo dõi execution, log và cảnh báo, xử lý lỗi pipeline, triển khai và tạm dừng môi trường. |

Các chức năng cốt lõi từ FR-01 đến FR-14 bao phủ quyền theo lớp, live/chat, ghi hình, replay, bản ghi lời và hậu kỳ tự động. Hỏi đáp, phát từ trình duyệt và học phần là các chức năng mở rộng theo FR-15–FR-17. Nhánh khảo sát còn có thay đổi chất lượng thích ứng S3.08. [SRS mục 2–3](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [S3.08](luu-luong-va-chi-phi.md#6-chất-lượng-thích-ứng-theo-mạng-s308-đo-ngày-28112026)

### 1.3 Tiêu chí đánh giá

| Câu hỏi | Tiêu chí kiểm chứng |
| --- | --- |
| Hậu kỳ chịu được đợt cuối tiết ở quy mô nào? | NFR-04/06 đặt mục tiêu 20 bản ghi khoảng 10 phút, p95 tổng thời gian tối đa 30 phút và task FFmpeg về 0 sau đợt tải. |
| Pipeline có xử lý được lỗi và sự kiện bất thường? | NFR-08–10 xét Redrive, sự kiện trùng, thiếu sự kiện và bảo toàn bản ghi gốc. |
| Hệ thống giới hạn quyền xem như thế nào? | NFR-12–14 kiểm token live, cookie replay, mạng riêng, IAM và mã hóa. |
| API, phát và xem lại đáp ứng ở mốc nào? | NFR-01–03, NFR-07 và NFR-11 dùng các phép đo độ trễ đầu cuối, 200 VU trong 5 phút và đồng bộ trạng thái. |
| Giải pháp có thể vận hành trong phạm vi đồ án? | NFR-15–18 xét theo dõi và cảnh báo, trần 150 USD, khả năng tái tạo môi trường và đánh giá chất lượng nội dung AI. |

Các mục tiêu trên lấy từ SRS v1.1. Cấu hình hiện thực và kết quả từng lượt đo được trình bày ở Chương 4–6. [SRS mục 4 và 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Đối chiếu kiến trúc](doi-chieu-srs-kien-truc.md)

## Chương 2. Cơ sở kỹ thuật của SyncStream

### 2.1 Phát trực tiếp và phát lại qua HLS

Giảng viên đưa luồng lên điểm ingest của IVS. Ở phía xem, HLS tổ chức luồng thành playlist và các đoạn media. Master playlist có thể tham chiếu nhiều rendition. Trình phát dùng các rendition đó khi thay đổi chất lượng theo băng thông hoặc khi người xem chọn tay. Với bản xem lại, CloudFront phục vụ playlist và các đoạn HLS qua cùng thư mục kênh, dùng quyền xem giới hạn theo thư mục. [Kiến trúc mục 1–2 và 5.4](<SyncStream — Kiến trúc cloud trên AWS.md>) · [API playback](../backend/app/routers/sessions.py) · [Kết quả S3.08](luu-luong-va-chi-phi.md#6-chất-lượng-thích-ứng-theo-mạng-s308-đo-ngày-28112026)

### 2.2 Điều phối theo sự kiện

Các sự kiện bắt đầu, mất tín hiệu và hoàn tất ghi hình có thể đến trễ, trùng hoặc sai thứ tự. Dispatcher lưu trạng thái chuyển tiếp có điều kiện. Step Functions điều phối việc tách âm thanh, chờ Transcribe và công bố kết quả. Tác vụ FFmpeg được cấp tài nguyên theo từng việc. Reconciler kiểm tra trạng thái định kỳ để nối lại đoạn xử lý còn thiếu. [SRS mục 6.1–6.3](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Mô tả pipeline](../pipeline/README.md)

### 2.3 Từ bản ghi đến tài liệu tra cứu

Khi IVS hoàn tất ghi hình, API xét quyền theo lớp và trạng thái bản ghi trước khi cấp quyền xem lại. Pipeline dùng các phần ghi theo thứ tự để tách âm thanh, nhận dạng lời nói và tổng hợp nội dung bài giảng. Bản ghi lời và các chương có mốc thời gian để sinh viên mở đoạn video tương ứng từ giao diện xem lại hoặc kết quả tìm kiếm. [SRS mục 5 và 6](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Mô tả pipeline](../pipeline/README.md)

## Chương 3. Dịch vụ AWS và quyết định lựa chọn

| Nhu cầu | Lựa chọn | Đánh đổi thiết kế |
| --- | --- | --- |
| Phát theo lớp, chat và tự ghi hình | IVS Low-Latency, IVS Chat và S3 | IVS xử lý luồng video và ghi hình. Độ ổn định còn phụ thuộc tuyến mạng từ máy phát tới ingest. |
| Website và API | S3, CloudFront, ALB nội bộ và ECS Fargate | CloudFront gom web, API và replay cùng điểm vào. API Fargate có thể co giãn, với độ trễ khi tăng task được quan sát trong k6. |
| Trạng thái và tìm kiếm | RDS PostgreSQL Single-AZ | Dữ liệu quan hệ và full-text nằm cùng một nơi. Chọn Single-AZ và quản lý kích thước pool theo giới hạn kết nối của môi trường. |
| Hậu kỳ | EventBridge, Lambda, Step Functions Standard và Fargate | Workflow có lịch sử, retry, Redrive và thời gian chờ cho job dài. Fargate cấp tài nguyên cho FFmpeg theo việc, với thời gian khởi động và quota cần đo. |
| Bản ghi lời và nội dung AI | Transcribe batch `vi-VN` và Bedrock | Chất lượng nhận dạng và độ đúng của nội dung AI cần chấm bằng mẫu bài giảng. |
| Bảo mật và vận hành | Cognito, IAM, Secrets Manager, SQS DLQ, CloudWatch, SNS và CDK | Phân vai trò, quản lý bí mật, theo dõi lỗi và giữ hạ tầng dưới dạng mã. Đường đi của lỗi từ EventBridge và Lambda được đánh giá riêng. |

[Kiến trúc mục 4–8](<SyncStream — Kiến trúc cloud trên AWS.md>) · [Mã AWS CDK](../infra/app.py) · [Kết quả k6 và giờ cao điểm](#65-hiệu-năng-api-và-giờ-cao-điểm-phát-thật)

IVS cung cấp ingest, phân phối low-latency và tự ghi hình. S3 kết hợp CloudFront giúp cấp quyền cho cả thư mục HLS bằng một bộ cookie. PostgreSQL phục vụ cả quan hệ lớp, ghi danh, buổi học và truy vấn full-text. Step Functions Standard lưu lịch sử, chờ job lâu và phục hồi theo bước; Fargate chạy FFmpeg theo từng việc để khoảng thời gian rảnh không cần giữ worker. Kiến trúc chọn một NAT instance và RDS Single-AZ để giảm chi phí nền trong phạm vi đồ án. [Kiến trúc mục 4 và 6](<SyncStream — Kiến trúc cloud trên AWS.md>)

Hai phép thử kỹ thuật ban đầu làm rõ lựa chọn kiến trúc. Transcribe `vi-VN` xử lý 22,5 phút âm thanh trong 120 giây và 61,3 phút trong 188 giây; công thức và tên riêng vẫn có lỗi nhận dạng. Spike Step Functions ghi nhận hai child và task lỗi, sau đó Redrive tạo child và task thứ ba thành công. Các phép thử đơn lẻ này bổ sung bằng chứng khả thi cho Transcribe và workflow con. [S0.05](s0.05-s0.06-transcribe-llm.md) · [S0.08](s0.07-s0.08-s0.09-quota-redrive-gia.md)

## Chương 4. Thiết kế và kiến trúc hệ thống

### 4.1 Sơ đồ tổng thể

CloudFront là điểm vào cho website, API và bản ghi xem lại. Luồng trực tiếp và chat đi giữa trình duyệt, ứng dụng phát và Amazon IVS. API cấp quyền, quản lý lớp và buổi, trả trạng thái, phục vụ tìm kiếm và hỏi đáp. Cách phân luồng này giúp lưu lượng video tới sinh viên do IVS hoặc CloudFront phục vụ, còn ECS và RDS chịu tải điều khiển và dữ liệu ứng dụng. [Kiến trúc mục 1–2](<SyncStream — Kiến trúc cloud trên AWS.md>) · [AppStack](../infra/syncstream_infra/app_stack.py)

```mermaid
flowchart LR
    Teacher["Giảng viên • OBS hoặc trình duyệt"] --> IVS["Amazon IVS • ADVANCED_HD cho kênh mới"]
    IVS -->|"HLS live có token"| Student["Sinh viên • trình duyệt"]
    Student <-->|"WebSocket + chat token"| Chat["IVS Chat"]
    Student --> CF["CloudFront"]
    Teacher --> CF
    Student -->|"Đăng nhập"| ID["Cognito"]
    CF -->|"Web tĩnh qua OAC"| WEB["S3 web"]
    CF -->|"Replay qua OAC + signed cookie"| REC["S3 ghi hình"]
    CF -->|"VPC origin"| ALB["ALB nội bộ"]
    ALB --> API["FastAPI trên ECS Fargate • 1–6 task"]
    API <--> DB["RDS PostgreSQL"]
    API --> AI["Amazon Bedrock"]
    IVS -->|"HLS gốc"| REC
    IVS --> E["EventBridge"]
    E --> D["Lambda dispatcher"]
    D <--> DB
    D --> SF["Step Functions Standard"]
    SF --> F["Fargate FFmpeg"]
    F <--> REC
    SF --> T["Lambda + Amazon Transcribe"]
    T <--> REC
    SF --> S["Lambda summarize"]
    S --> AI
    S <--> REC
    SF --> P["Lambda publish"]
    REC --> P
    P --> DB
    SF -->|"Sự kiện trạng thái"| E
    E --> X["Lambda status-sync"]
    X --> DB
    SCH["EventBridge Scheduler • 10 phút"] --> R["Lambda reconciler"]
    R -->|"Đối soát execution và khởi động buổi bị sót"| SF
    R <--> DB
```

Sơ đồ dùng mặc định `ADVANCED_HD` cho kênh mới. Kênh tạo trước đó có thể là `BASIC`. Đối chiếu các nhãn hạ tầng và yêu cầu với [bảng đối chiếu SRS và kiến trúc](doi-chieu-srs-kien-truc.md).

### 4.2 Kiến trúc mạng và quyền truy cập

Client truy cập CloudFront qua HTTPS. CloudFront gọi ALB qua VPC origin bằng HTTP cổng 80, ALB chuyển tới app cổng 8000. ALB và task API đều dùng địa chỉ riêng. API, FFmpeg và các Lambda trong VPC chia sẻ `AppSg`. Hai AZ phục vụ bố trí ALB và workload, còn NAT, RDS và cấu hình tối thiểu một API task là các điểm lỗi đơn của môi trường đồ án. [Kiến trúc mục 4, 5 và 7](<SyncStream — Kiến trúc cloud trên AWS.md>) · [CDK Network](../infra/syncstream_infra/network.py) · [CDK App](../infra/syncstream_infra/app_stack.py)

| Mạng | Thành phần và kết nối |
| --- | --- |
| VPC `10.20.0.0/16`, hai AZ | Phân vùng public, private app và private data. |
| Public subnet | Một NAT instance `t3.small` phục vụ đường ra của private app. |
| Private app subnet | ALB nội bộ, API task, FFmpeg task và Lambda cần truy cập RDS. S3 Gateway Endpoint cung cấp đường tới S3. |
| Private data subnet | RDS PostgreSQL Single-AZ. Security group của RDS chỉ cho phép TCP 5432 từ nhóm ứng dụng. |
| Ngoài VPC | Lambda Transcribe và summarize gọi các dịch vụ AWS phù hợp theo IAM role. |

[CDK Network](../infra/syncstream_infra/network.py) · [CDK Data](../infra/syncstream_infra/data.py) · [CDK Pipeline](../infra/syncstream_infra/pipeline.py)

### 4.3 Buổi học trực tiếp và ghi hình

- Khi tạo buổi, backend tạo một kênh IVS có xác thực và một phòng IVS Chat. Giảng viên của lớp lấy stream key và phát bằng OBS hoặc IVS Web Broadcast SDK. Sinh viên nhận token xem ES384 có hạn 10 phút và token chat theo quyền. Giảng viên có quyền xóa tin và ngắt kết nối người gửi. [SRS mục 5.1 và 6.6](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Tích hợp AWS](../backend/app/aws.py) · [Phát từ trình duyệt](../frontend/src/components/BrowserBroadcast.tsx)
- Sự kiện `Stream End` cập nhật `stream_online`. Buổi chuyển sang `ENDED` khi giảng viên kết thúc hoặc khi reconciler xác định buổi đã mất tín hiệu đủ lâu. Hệ thống lưu từng mảnh ghi hình và chốt `RECORDED` khi buổi đã kết thúc, không còn mảnh đang ghi và có ít nhất một mảnh tốt. [SRS mục 6.1–6.2](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Dispatcher](../pipeline/lambdas/dispatcher/handler.py) · [Reconciler](../pipeline/lambdas/dispatcher/reconciler.py)
- Khi có `RECORDED`, API cấp ba signed cookie CloudFront có hạn 2 giờ, giới hạn đúng thư mục kênh. CloudFront kiểm tra cookie và đọc S3 qua Origin Access Control (OAC). API trả `fragment_urls`; web nối các playlist theo thứ tự, thêm `EXT-X-DISCONTINUITY` và rơi về mảnh đầu nếu nối lỗi. Playlist nối hiện chọn rendition cao nhất của từng mảnh, vì vậy bằng chứng ABR của bản ghi một mảnh chỉ áp dụng cho luồng phát từ master playlist gốc. [Kiến trúc mục 5.4](<SyncStream — Kiến trúc cloud trên AWS.md>) · [API playback](../backend/app/routers/sessions.py) · [Ghép HLS](../frontend/src/lib/hlsStitch.ts) · [Replay player](../frontend/src/components/ReplayPlayer.tsx)
- Bản ghi gốc nằm dưới `ivs/*`. Bucket policy chặn `PutObject` và `DeleteObject` ở prefix đó, ngoại lệ là service-linked role của IVS trong tài khoản, kể cả tên có hậu tố vùng. Web, bản ghi và tài liệu dùng các bucket riêng chặn truy cập công khai, mã hóa SSE-S3 và yêu cầu HTTPS. Với học phần và bài tập, API kiểm quyền theo lớp và cấp URL S3 ký sẵn 15 phút cho file tối đa 50 MB. [SRS mục 5.6 và 6.4](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [CDK Data](../infra/syncstream_infra/data.py) · [API học phần](../backend/app/routers/modules.py)

| Trục trạng thái | Chuyển tiếp chính |
| --- | --- |
| `session_status` | `SCHEDULED → LIVE → ENDED`. Mất tín hiệu cập nhật riêng `stream_online`; buổi được kết thúc qua API hoặc theo điều kiện của reconciler. |
| `recording_status` | `NONE → RECORDING → RECORDED` khi đủ điều kiện chốt. Buổi chỉ có mảnh lỗi chuyển `RECORDING_FAILED`. |
| `processing_status` | `NOT_STARTED → PROCESSING → READY`. Execution lỗi có thể chuyển sang `FAILED`; Redrive đưa trở lại `PROCESSING`. |

[SRS mục 6.1–6.2](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Dispatcher](../pipeline/lambdas/dispatcher/handler.py) · [Đồng bộ execution](../pipeline/lambdas/dispatcher/status_sync.py)

### 4.4 Pipeline hậu kỳ và phục hồi

EventBridge chuyển sự kiện IVS tới dispatcher. Dispatcher, API kết thúc buổi và reconciler đều có đường khởi động workflow cha với tên `ss-{session_id}`. Câu cập nhật có điều kiện xử lý sự kiện trùng và đến muộn. Input triển khai thêm `recording_prefixes` cho mọi mảnh đã hoàn tất, bên cạnh `recording_prefix` và `language`. [SRS mục 6.1–6.4](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Hợp đồng input triển khai](../pipeline/README.md)

| Bước | Xử lý và hành vi khi chạy lại |
| --- | --- |
| `EXTRACT_AUDIO` | Workflow cha gọi workflow con và đợi kết quả. Workflow con chạy một Fargate task ARM64 1 vCPU, 2 GiB RAM, 30 GiB đĩa tạm và kiểm tra mã thoát của FFmpeg. Task chọn rendition nhẹ nhất có âm thanh, nối âm thanh các mảnh và ghi `derived/{session_id}/audio.m4a`. Mỗi lần retry ở bước cha tạo workflow con mới, chạy lại FFmpeg. [ASL workflow con](../pipeline/statemachine/extract-audio.asl.json) · [FFmpeg](../pipeline/ffmpeg/extract.py) |
| `TRANSCRIBE` | Lambda tạo hoặc lấy lại job batch `ss-{session_id}` với `vi-VN`. Workflow đợi 30 giây giữa các lần kiểm tra. Khi hoàn thành, Lambda tạo `transcript.json` gồm các đoạn khoảng 30 giây. Job thất bại được xóa để lần retry có thể tạo lại. [Lambda Transcribe](../pipeline/lambdas/transcribe_step/handler.py) |
| `SUMMARIZE` | Lambda gọi Claude Haiku 4.5 trên Amazon Bedrock qua inference profile global, mặc định reserved concurrency 3. Lambda kiểm tra tóm tắt, mã đoạn của chương và thứ tự rồi ghi `summary.json`. Workflow retry với backoff và jitter khi bị throttle. [Cấu hình model](../infra/syncstream_infra/config.py) · [Lambda summarize](../pipeline/lambdas/summarize/handler.py) |
| `PUBLISH` | Lambda lấy mốc thời gian từ bản ghi lời và ghi lại các đoạn, chương, tóm tắt trong một transaction PostgreSQL, đồng thời chuyển buổi sang `READY`. [Lambda publish](../pipeline/lambdas/dispatcher/publish.py) |

Workflow cha có timeout 2 giờ và giữ trạng thái lỗi tại bước đã hết lượt retry để phục vụ Redrive. Theo hợp đồng dự án, Redrive dùng định nghĩa cũ và chỉ khả dụng trong 14 ngày. Khi cần chạy với định nghĩa mới hoặc đã hết cửa sổ này, quy ước vận hành dùng execution mới `ss-{session_id}-r{n}`. Lambda status-sync cập nhật lỗi và bước lỗi từ trạng thái và lịch sử execution. [SRS mục 6.3](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [ASL workflow cha](../pipeline/statemachine/pipeline.asl.json) · [Status-sync](../pipeline/lambdas/dispatcher/status_sync.py)

Mỗi 10 phút, Scheduler gọi reconciler. Lambda tìm mốc `recording-ended.json` trong S3 để bổ sung mảnh còn thiếu, so trạng thái luồng với IVS, khởi động các buổi `RECORDED` còn `NOT_STARTED` và đồng bộ execution đã dừng mà RDS vẫn ghi `PROCESSING`. Reconciler có thể tự kết thúc buổi `LIVE` sau khoảng 30 phút mất tín hiệu và dọn kênh/phòng chat của buổi đã ghi hình. Nếu sự kiện bắt đầu bị lỡ và buổi vẫn `SCHEDULED` khi reconciler nhìn thấy kênh đã tắt, nhánh tự kết thúc có thể bỏ qua buổi đó. Phạm vi phục hồi video giới hạn ở những mảnh đã được IVS ghi. [Kiến trúc mục 7.2](<SyncStream — Kiến trúc cloud trên AWS.md>) · [Reconciler](../pipeline/lambdas/dispatcher/reconciler.py) · [Đối chiếu NFR-10](doi-chieu-srs-kien-truc.md)

### 4.5 Xem lại, tìm kiếm và trợ giảng

Trong giai đoạn xem lại, tìm kiếm lọc tối đa 12 đoạn ứng viên bằng full-text PostgreSQL rồi dùng Bedrock chọn tối đa 5 khoảng thời gian. Khi Bedrock lỗi, API vẫn trả các đoạn khớp chữ. Ask the Lecture lấy đoạn quanh vị trí đang xem và đoạn liên quan theo full-text, có thể kèm ảnh JPEG do trình duyệt gửi, rồi kiểm tra mã đoạn được trích dẫn trước khi trả mốc từ RDS. Hai luồng gọi Bedrock từ API và yêu cầu model trả theo tool schema. [SRS mục 5.3–5.4 và 6.5](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Tìm kiếm](../backend/app/search_ai.py) · [Hỏi đáp](../backend/app/ask_ai.py) · [Bedrock Converse](../backend/app/aws.py)

### 4.6 Dữ liệu và hợp đồng API

PostgreSQL lưu lớp, ghi danh, buổi học, mảnh ghi hình, đoạn bản ghi lời và chương. Sinh viên và giảng viên được định danh bằng Cognito. Một lớp có nhiều lượt ghi danh và buổi học. Một buổi có thể tham chiếu nhiều mảnh, và mỗi đoạn bản ghi lời hoặc chương đều gắn với đúng buổi. Học phần và bài nộp lưu metadata trong RDS; file nằm trong bucket tài liệu. [Mô hình PostgreSQL](../backend/app/db/models.py) · [SRS mục 5.6 và 6.1](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

| Nơi lưu | Dữ liệu |
| --- | --- |
| S3 ghi hình, `ivs/v1/…` | HLS gốc và metadata của các mảnh IVS. |
| S3 ghi hình, `derived/{session_id}/` | Âm thanh, phản hồi Transcribe, bản ghi lời đã chia đoạn và tóm tắt. |
| S3 tài liệu, `materials/` và `submissions/` | File học phần và file nộp bài. |
| RDS | Quyền theo lớp, trạng thái buổi và execution, nội dung có mốc thời gian để đọc và tìm kiếm. |

API dùng tiền tố `/api`. Ba điểm nối chính của vòng đời buổi học là `POST /sessions/{id}/end`, `GET /sessions/{id}/status` và `GET /sessions/{id}/playback`. OpenAPI đi cùng mã backend, bao gồm thao tác sửa và xóa buổi thêm tại S3.07. [SRS mục 6.4–6.6](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [OpenAPI hiện thực](../backend/openapi.json) · [Router buổi học](../backend/app/routers/sessions.py)

## Chương 5. Hiện thực, triển khai và vận hành

### 5.1 Cấu trúc mã nguồn

| Thành phần | Phạm vi hiện thực |
| --- | --- |
| `frontend/` | React, Vite và máy phát/nhận IVS, luồng xem lại, học phần, tìm kiếm và hỏi đáp. |
| `backend/` | FastAPI, xác thực Cognito, phân quyền theo lớp, tích hợp dịch vụ AWS, mô hình và migration PostgreSQL. |
| `pipeline/` | Hai định nghĩa ASL, Lambda xử lý sự kiện và hậu kỳ, container FFmpeg và kiểm thử từng phần. |
| `infra/` | CDK Python, năm stack CloudFormation và kiểm thử cấu hình. |
| `scripts/` | Kịch bản thực nghiệm, tải k6, công cụ vận hành và hồ sơ bằng chứng cục bộ. |

[README dự án](../README.md) · [Backend](../backend/README.md) · [Frontend](../frontend/README.md) · [Hướng dẫn thực nghiệm](../scripts/THUC-NGHIEM.md)

### 5.2 Hạ tầng theo AWS CDK

| Stack | Tài nguyên và cấu hình từ mã nguồn |
| --- | --- |
| **Network** | VPC `10.20.0.0/16` trên 2 AZ, mỗi AZ có subnet public, app private và data isolated. Một EC2 NAT instance `t3.small` đặt ở public subnet với cảnh báo phục hồi EC2. S3 Gateway Endpoint phục vụ lưu lượng S3 từ subnet app. [CDK Network](../infra/syncstream_infra/network.py) |
| **Data** | RDS PostgreSQL 17 `db.t4g.micro` Single-AZ, 20 GiB gp3 và giới hạn autoscaling lưu trữ 30 GiB. RDS mã hóa, đặt trong subnet isolated và nhận TCP 5432 từ security group ứng dụng. S3 riêng lưu bản ghi, dữ liệu hậu kỳ và dữ liệu thử. Cấu hình IVS dùng cửa sổ kết nối lại 60 giây. IVS Chat ghi CloudWatch Logs. [CDK Data](../infra/syncstream_infra/data.py) |
| **Auth** | Cognito User Pool đăng ký bằng email, hai nhóm `teacher` và `student`, app client web không có client secret. API xác minh chữ ký, issuer, hạn, loại access token và client ID, rồi kiểm tra vai trò và ghi danh theo lớp. [CDK Auth](../infra/syncstream_infra/auth.py) · [Xác thực API](../backend/app/auth.py) · [Quyền theo lớp](../backend/app/deps.py) |
| **App** | ECS Fargate ARM64 cho FastAPI, mỗi task 0,25 vCPU và 512 MiB, tối thiểu 1 và tối đa 6 task. ALB nội bộ, CloudFront VPC origin, S3 web và S3 tài liệu. Image build bằng CDK assets và lưu trên ECR khi triển khai. [CDK App](../infra/syncstream_infra/app_stack.py) |
| **Pipeline** | Hai Step Functions Standard, ECS task definition cho FFmpeg, sáu Lambda, EventBridge, Scheduler, SQS DLQ, CloudWatch và SNS. Dispatcher, publish, status-sync và reconciler ở subnet app vì cần RDS. Transcribe-step và summarize chạy ngoài VPC. [CDK Pipeline](../infra/syncstream_infra/pipeline.py) |

Kiểm tra cục bộ tại commit khảo sát cho kết quả **14/14 test CDK đạt** và tổng hợp thành công **5 mẫu CloudFormation** ở chế độ offline, với placeholder key và bỏ bundling. Mẫu Data có cả quyền đọc S3 cho CloudFront và điều kiện chặn sửa bản ghi gốc. Kết quả synth kiểm tra cấu hình hạ tầng dưới dạng mã. Trạng thái triển khai và tài nguyên đang hoạt động cần kiểm tra trên tài khoản AWS.

### 5.3 Tích hợp và triển khai liên tục

GitHub Actions chạy CI cho PR vào `main` và khi push lên `main`. Workflow triển khai dùng OIDC giới hạn nhánh `main`; push chạy `cdk diff`, thao tác chạy workflow thủ công mới triển khai App và Pipeline. Các script vận hành có thể đưa API về 0, dừng RDS và NAT rồi khôi phục về 1–6 task. ALB, lưu trữ và một số tài nguyên giữ lại vẫn có chi phí khi tạm dừng. Tiêu chí NFR-17 về tự deploy khi merge và bằng chứng dựng/dọn môi trường disposable cần được đánh giá theo workflow đang dùng; bucket tài liệu hiện đặt `RETAIN` cho mọi stage. [CI](../.github/workflows/ci.yml) · [Deploy OIDC](../.github/workflows/deploy.yml) · [Tạm dừng](../scripts/aws-pause.sh) · [Khôi phục](../scripts/aws-resume.sh) · [CDK App](../infra/syncstream_infra/app_stack.py)

### 5.4 Co giãn và quan sát

Ở hậu kỳ, một bản ghi tới bước tách âm thanh kích hoạt một Fargate task chạy theo việc. Sức xử lý phụ thuộc quota vCPU, thời gian khởi chạy task và quota của Transcribe, Lambda và Bedrock. Ở API, ECS Service dùng target tracking CPU 60% và 2.000 request/phút/target. Backend giới hạn số request chạy đồng thời theo pool 5 kết nối thường + 3 overflow mỗi task, trả kết nối trước các lời gọi AWS phù hợp và cache thông tin kênh IVS trong RAM từng task. Sáu task có tối đa 48 kết nối theo cấu hình pool, trước khi tính Lambda và các kết nối vận hành. [Kiến trúc mục 6](<SyncStream — Kiến trúc cloud trên AWS.md>) · [CDK App](../infra/syncstream_infra/app_stack.py) · [Giới hạn đồng thời](../backend/app/concurrency.py) · [Pool](../backend/app/db/session.py)

Dashboard CloudWatch có execution, thời gian tổng pipeline, Lambda, DLQ, reconciler, p95 ALB và RDS. Widget API có nhãn số task nhưng hiện vẽ CPU. Số task FFmpeg đồng thời và thời gian từng bước lấy từ sự kiện ECS trong CloudWatch Logs và lịch sử Step Functions. CDK khai báo alarm và SNS, còn bộ lọc sự cố ghi hình trong CDK đang tìm các trường khác với log lỗi ghi hình của dispatcher. Phạm vi DLQ được khai báo là target EventBridge. Log dispatcher, FFmpeg và IVS Chat giữ một tháng; một số thành phần khác giữ 7 ngày. Để chốt NFR-15, cần bằng chứng về đường đi của lỗi hàm, lịch sử alarm và việc nhận thông báo. [Kiến trúc mục 8](<SyncStream — Kiến trúc cloud trên AWS.md>) · [CDK Pipeline](../infra/syncstream_infra/pipeline.py) · [Đối chiếu NFR-15](doi-chieu-srs-kien-truc.md#điểm-lệch-cần-ghi-trong-báo-cáo)

### 5.5 Demo chức năng

Kịch bản D1 bắt đầu bằng việc giảng viên tạo buổi phát và sinh viên ghi danh. Trong giờ học, sinh viên xem live và chat. Sau khi giảng viên kết thúc, người đã ghi danh mở được replay khi đã chốt bản ghi. Khi pipeline báo `READY`, trang xem lại hiển thị chương và các đoạn bản ghi lời có thể bấm để tua. Hồ sơ ngày 13/11 ghi nhận một buổi phát thật với một giảng viên, ba sinh viên và bản ghi 51 phút. [SRS mục 8.2](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Kết quả D1](tong-quan-da-lam.md#101-giai-đoạn-2-mvp)

## Chương 6. Thực nghiệm, năng lực đáp ứng và chi phí

### 6.1 Phương pháp đo

Các lượt E1–E3 và k6 có log gốc ngày 19–20/11 trong `scripts/out/`. Số S3.08 ngày 28/11 lấy từ ghi chép thực nghiệm trong repo. Các file `scripts/out/` được Git bỏ qua và có thể chứa định danh phiên thử. [SRS mục 8.1](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Hướng dẫn thực nghiệm](../scripts/THUC-NGHIEM.md) · [Số liệu S3.08](luu-luong-va-chi-phi.md#6-chất-lượng-thích-ứng-theo-mạng-s308-đo-ngày-28112026)

Trong báo cáo, p50 là trung vị và p95 là phân vị 95 của phép đo. VU là người dùng ảo tạo tải HTTP theo kịch bản k6; một VU có thể thực hiện nhiều request. Cách chọn mốc khác nhau giữa các phép thử. E1 đo từ lúc gửi sự kiện mô phỏng đến khi execution kết thúc, giờ cao điểm đo từ lúc kết thúc buổi đến `READY`, còn S3.08 đo độ trễ từng đoạn truyền tới CDN. Mỗi bảng ghi mốc của chính lượt đo đó. [Script E1](../scripts/e1_burst.py) · [Kịch bản k6](../scripts/k6/nfr07.js) · [Giờ cao điểm](../scripts/peak20.py)

### 6.2 E1 – Tải hậu kỳ cuối tiết

Ngày 19/11, ba lượt chạy trên `dev` dùng các bản HLS khoảng 10 phút trong `test-recordings/` và sự kiện giả lập qua EventBridge. Cấu hình bật rule thử trên `dev` khác kịch bản stage `test` riêng của SRS 8.1. Thời gian tổng tính từ mốc gửi sự kiện đến lúc execution dừng, thời gian chờ task tính tới lúc task chạy.

| Lượt | Khoảng gửi 20 sự kiện | Execution thành công | Tổng p50 / p95 | Đỉnh task / cuối lượt | p95 chờ task | Throttle |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Rải 1](../scripts/out/e1-1119-1800-report.json) | 311,0 s | 20/20 | 124,8 / 137,5 s | 4 / 0 | 36,6 s | 0 |
| [Rải 2](../scripts/out/e1-1119-1810-report.json) | 311,2 s | 20/20 | 152,2 / 243,4 s | 4 / 0 | 31,0 s | 0 |
| [Dồn](../scripts/out/e1-1119-1924-report.json) | 3,7 s | 20/20 | 139,2 / 181,2 s | 20 / 0 | 21,5 s | 29 |

Cả ba lượt có p95 dưới mục tiêu 1.800 giây; lượt dồn nằm trong cửa sổ 300 giây và cả 29 lần throttle được retry thành công. Hai lượt rải vượt cửa sổ 5 phút khoảng 11 giây vì script cộng thời gian gọi `PutEvents` vào khoảng nghỉ giữa các lần gửi. Vì vậy số liệu có thể dùng chứng minh thời gian xử lý và co giãn, với sai lệch về thời lượng cửa sổ được ghi rõ khi đối chiếu hai lượt lặp theo SRS. [Script E1](../scripts/e1_burst.py) · [SRS NFR-04 và NFR-06](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

Ở lượt dồn, p95 của từng bước lần lượt là **66,8 s** cho FFmpeg, **62,0 s** cho Transcribe, **59,7 s** cho summarize và **1,9 s** cho publish. Với tải dồn, p95 summarize tăng so với khoảng 5,3 s ở hai lượt rải, cùng lúc xuất hiện 29 lần throttle. Thời gian của từng bước và p95 toàn workflow được tính trên các tập quan sát tương ứng. [Lượt dồn](../scripts/out/e1-1119-1924-report.json) · [Lượt rải 1](../scripts/out/e1-1119-1800-report.json) · [Lượt rải 2](../scripts/out/e1-1119-1810-report.json)

### 6.3 E2 – Phục hồi và tính lặp an toàn

| Ca | Kết quả quan sát |
| --- | --- |
| HLS hỏng | Workflow chuyển `FAILED` tại `EXTRACT_AUDIO` sau 153,5 s. Sau khi thay dữ liệu thử và Redrive, workflow cũ thành công sau khoảng 125,2 s, RDS trở lại `READY` với 22 đoạn và 6 chương. |
| Âm thanh im lặng | Workflow `FAILED` tại `TRANSCRIBE` sau 79,0 s vì không nhận ra lời. Log chỉ chứng minh phát hiện và lưu đúng bước lỗi. |
| Sự kiện trùng | Gửi lại ba sự kiện `Recording End`. Trước và sau đều có một execution, một job Transcribe, 22 đoạn và 6 chương. |
| Thiếu sự kiện IVS | Trong cửa sổ rule bị tắt, buổi đi từ `ENDED/NONE/NOT_STARTED` sang `RECORDED/PROCESSING` sau 138 s tính từ lúc API kết thúc buổi. Rule được bật lại. Kết quả đo thời gian tới lúc pipeline chạy, với mốc bắt đầu là thao tác kết thúc buổi. |
| Dừng task API dưới tải | Với một task tối thiểu, ECS thay task sau khoảng 47 s. Toàn lượt k6 có 1.964/15.844 request lỗi (12,40%). |

E2 đã có bằng chứng cho Redrive tại bước tách âm thanh, đối soát thiếu sự kiện, chống xử lý trùng và API phục hồi sau mất task. Hồ sơ hiện thiếu lượt Redrive thành công từ `TRANSCRIBE` và `SUMMARIZE`, thời gian nhận cảnh báo, cùng bản đối chiếu object gốc trước và sau. [Log E2](../scripts/out/e2-log.jsonl) · [k6 khi dừng task](../scripts/out/k6-kill-report.json) · [SRS mục 8.1](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

### 6.4 E3 – Quyền truy cập và mạng

- **Live:** 8/8 kiểm tra đạt. Thành viên lấy được token và playlist trả 200. API trả 401 khi thiếu đăng nhập, 404 với người ngoài lớp. IVS chặn token thiếu, sửa chữ ký và hết hạn; cấp token mới thì xem tiếp được.
- **Replay:** 5/5 kiểm tra đạt. Playlist trả 200 khi có đúng cookie. CloudFront trả 403 khi thiếu cookie, cookie bị sửa hoặc cookie thuộc kênh khác.
- **IAM:** ma trận mô phỏng mới nhất có 45 ca, 44 khớp. Cả 37 phép thử cần từ chối đều bị từ chối. Một đối chứng `StartTranscriptionJob` báo `implicitDeny`, dù job chạy thành công trong E1. Tám lời gọi thật ngoài phạm vi bằng role API đều bị từ chối. Các role pipeline còn lại trong ma trận được kiểm bằng mô phỏng.
- **Mạng và mã hóa:** 3/3 kiểm tra mạng và 8/8 kiểm tra cấu hình NFR-14 đạt. RDS có địa chỉ riêng và kết nối TCP 5432 từ internet thất bại. Lượt thử ghi nhận `rds.force_ssl=1`, mã hóa RDS, S3 chặn truy cập công khai và SSE-S3, cùng cấu hình HTTPS phía client của CloudFront.

[Kết quả E3](../scripts/out/e3-results.json) · [Ma trận IAM mới nhất](../scripts/out/e3-iam-matrix.json) · [Script kiểm tra](../scripts/e3_security.py) · [Kiến trúc mục 5](<SyncStream — Kiến trúc cloud trên AWS.md>)

### 6.5 Hiệu năng API và giờ cao điểm phát thật

| Lượt | Kết quả và phạm vi kết luận |
| --- | --- |
| [200 VU trong 5 phút](../scripts/out/k6-5phut-report.json) | 15.872 request, 52,5 request/s, 0 lỗi, p95 **584 ms**. Đạt ngưỡng lỗi dưới 1% và vượt mục tiêu độ trễ 500 ms của NFR-07. |
| [200 VU trong lượt khoảng 14 phút](../scripts/out/k6-autoscale-report.json) | 51.623 request, 61,2 request/s, 0 lỗi, p95 **394 ms**, một task. Đây là phép đo ở cửa sổ dài hơn. |
| [400 VU trước khi chốt bản sửa](../scripts/out/k6-400vu-report.json) | Hai lượt ghi nhận 46,6% và 51,2% request lỗi do nghẽn pool DB và threadpool theo phân tích của nhóm. CPU thấp trong lúc chờ I/O khiến chính sách theo CPU phản ứng chậm. |
| [400 VU sau khi sửa pool và cho co giãn tới 6 task](../scripts/out/k6-400vu-6task-report.json) | 91.444 request, 663 lỗi (0,725%), p95 **1,88 s** tính cả lúc co giãn. Phần lỗi còn lại được nhóm truy về IVS `GetChannel`; bản sau thêm cache kênh theo task. |
| [20 luồng thật + 300 VU trước bản sửa](../scripts/out/k6-peak20-lan1-300vu-summary.json) | API p95 khoảng 60 s và lỗi 34,53%. Theo nhật ký nhóm, cả 20 lệnh kết thúc buổi đầu tiên bị timeout. Sau deploy bản sửa, 20/20 buổi tới `READY`, p50 304 s và p95 336 s tính từ lúc kết thúc. |
| [20 luồng thật + 400 VU sau bản sửa, chiều 20/11](../scripts/out/peak20.json) | 67.888 request, **2 lỗi** (0,00295%), p95 **918 ms**. ECS lên tới 6 task. 20/20 lệnh kết thúc thành công lần đầu và 20/20 buổi tới `READY`, p50 276 s, p95 300 s. Lượt này có 10/20 luồng báo `STARVING` tại đường truyền phát lên Mumbai, có thể làm nhẹ tải xử lý bản ghi. [k6 gốc](../scripts/out/k6-peak20-summary.json) |

Polling 3 giây với 800 người xem cho khoảng **267 request/s** nếu tất cả cùng duy trì polling, cộng thêm đợt xin token lúc vào lớp. Lượt 400 VU phối hợp với 20 luồng phát thật đạt trung bình khoảng **112,6 request/s**. Kịch bản k6 tạo tải HTTP vào API, còn quota IVS và tải phân phối video tới người xem cần bằng chứng riêng. Thử nghiệm 20 luồng chứng minh pipeline xử lý được 20 buổi trong điều kiện đã đo. [Số liệu tải, mục 2–4](luu-luong-va-chi-phi.md) · [k6 giờ cao điểm](../scripts/out/k6-peak20-summary.json) · [Kịch bản k6](../scripts/k6/nfr07.js)

### 6.6 Chất lượng thích ứng và các chỉ tiêu còn mở

Lượt S3.08 ngày **28/11/2026** dùng kênh `ADVANCED_HD` với preset `CONSTRAINED_BANDWIDTH_DELIVERY`. Các kết quả dưới đây lấy từ biên bản S3.08. [Kết quả S3.08, mục 6](luu-luong-va-chi-phi.md#6-chất-lượng-thích-ứng-theo-mạng-s308-đo-ngày-28112026) · [Cấu hình IVS](../backend/app/aws.py)

| Phép kiểm tra | Kết quả và phạm vi |
| --- | --- |
| Rendition live và replay một mảnh | 5 mức đã thấy trong lần thử: 720p **1,94 Mbps**, 480p **0,78**, 360p **0,40**, 160p **0,22**, audio-only **0,14**. Signed cookie dùng được với cả 5 mức của bản ghi thử. |
| Chọn chất lượng thủ công | Với trình phát IVS ở `dev:mock` và luồng HLS nhiều mức, chuyển xuống mức thấp nhất làm khung hình đổi kích thước sau khoảng **3 s**. Lựa chọn vẫn giữ sau khi tải lại trang. |
| Độ trễ đoạn lên CDN | **24 mẫu** ở 720p và 160p, trung vị **1,2 s**, lớn nhất **4,2 s** từ lúc IVS ghi đoạn đến lúc đoạn có trên CDN. NFR-01/NFR-21 cần thêm phép đo từ màn hình phát tới màn hình xem, gồm cả bộ đệm trình phát. |
| Hậu kỳ với audio-only | Buổi **150 s** tới `READY` sau **252 s** tính từ lúc kết thúc. FFmpeg tải **17 file** từ rendition audio-only, cho **148,1 s** âm thanh (**1,16 MB**). |

D1 ghi nhận một buổi 51 phút xử lý trong 7 phút 05 giây, và khoảng 120 giây từ dừng phát tới khi xem lại được. Kết quả giờ cao điểm có p95 134 giây tới trạng thái `RECORDED`, một mốc khác thời điểm trình phát tải và phát thành công đoạn đầu. NFR-02, NFR-03 và NFR-11 cần đối chiếu đúng mốc đo, cỡ mẫu và đối tượng của SRS mục 4. NFR-18 có bộ 5 bài và 25 câu hỏi mẫu; các ô người chấm, tỉ lệ lỗi từ và độ lệch chương trong bảng vẫn để trống. [D1, mục 10.1](tong-quan-da-lam.md#101-giai-đoạn-2-mvp) · [Giờ cao điểm](../scripts/out/peak20.json) · [Bảng chấm NFR-18](../scripts/out/nfr18/bang-cham.md) · [SRS mục 4](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

### 6.7 Dự báo tải và chi phí

Mức **7,14 USD** là chi phí sử dụng được ghi nhận tới **14/11/2026**, đã được credit bù theo tài liệu nhóm. E1 ghi ước tính khoảng **1,20 USD Transcribe** mỗi lượt 20 bản ghi 10 phút, cộng khoảng 0,02 USD cho FFmpeg và Step Functions; Bedrock và Lambda nằm ngoài subtotal này. Trần 150 USD áp dụng cho đồ án. Số chốt cả kỳ và trạng thái Budget trên tài khoản hiện tại cần bản xuất billing; CDK trong nhánh chưa định nghĩa AWS Budgets dù Kiến trúc mục 5.5 đưa vào phạm vi. [Chi phí, mục 5](luu-luong-va-chi-phi.md) · [Kết quả E1](../scripts/out/e1-1119-1924-report.json) · [Ghi chú Budget S0.02](s0.07-s0.08-s0.09-quota-redrive-gia.md) · [CDK entry point](../infra/app.py)

Với kịch bản tối đa 20 lớp × 3 ca × 22 ngày, mỗi buổi 60 phút, tổng tải là **1.320 giờ lớp/tháng**. Nếu tất cả buổi dài 45 phút thì tổng là **990 giờ lớp/tháng**. Bảng giá nhóm dùng cho `BASIC` ước **4,65 USD/giờ lớp HD** với 40 người xem trọn buổi và khoảng **78 USD/tháng** chi phí nền. Đây là mô hình chi phí từ giả định sử dụng và đơn giá ghi trong repo. Khoản IPv4 gộp NAT và ALB trong bảng nền cần đối chiếu hóa đơn vì ALB của CDK là internal. [Chi phí, mục 1 và 5](luu-luong-va-chi-phi.md) · [Cấu hình ALB](../infra/syncstream_infra/app_stack.py)

Với 1.320 giờ lớp, phép tính **78 + 1.320 × 4,65** cho khoảng **6.220 USD/tháng** ở cấu hình `BASIC` và toàn bộ lượt xem HD. Trong 4,65 USD mỗi giờ lớp, riêng lượt xem HD chiếm 3,68 USD, khoảng 79%. Số người xem và thời lượng họ xem là biến chính của dự toán; dự toán dùng cho quy mô một khoa cần giữ riêng với hóa đơn của đồ án. [Chi phí, mục 5](luu-luong-va-chi-phi.md)

Riêng phần IVS với 40 người xem và kênh `ADVANCED_HD`, mô hình giá của nhóm cho **4,53 USD/giờ** khi tất cả xem 720p, **3,61 USD/giờ** khi 20 người ở 720p và 20 người ở SD, và **3,15 USD/giờ** khi 10 người ở 720p và 30 người ở SD. Mốc `BASIC` với toàn bộ người xem HD là 3,88 USD/giờ. Tiền lưu bản ghi nhiều rendition và tỉ lệ chọn chất lượng thực tế cần tính riêng khi lập dự toán. [Chi phí S3.08, mục 6](luu-luong-va-chi-phi.md)

Để so sánh các kịch bản ở cùng 1.320 giờ lớp/tháng, giữ chi phí nền **78 USD/tháng** và chi phí ngoài IVS **0,77 USD/giờ lớp** theo mô hình gốc. Thay chi phí IVS mỗi giờ bằng kết quả S3.08, rồi cộng chi phí nền. Bảng dùng tỉ lệ người xem giả định và chưa cộng phần S3 tăng thêm do ghi nhiều mức. [Giả định và đơn giá của nhóm](luu-luong-va-chi-phi.md)

| Cấu hình giả định | IVS mỗi giờ lớp | Tổng dự toán mỗi tháng |
| --- | ---: | ---: |
| `BASIC`, 40 HD | 3,88 USD | Khoảng 6.220 USD |
| `ADVANCED_HD`, 40 HD | 4,53 USD | Khoảng 7.074 USD |
| `ADVANCED_HD`, 20 HD + 20 SD | 3,61 USD | Khoảng 5.860 USD |
| `ADVANCED_HD`, 10 HD + 30 SD | 3,15 USD | Khoảng 5.252 USD |

### 6.8 Đối chiếu nghiệm thu

| Yêu cầu SRS | Kết quả đối chiếu | Trạng thái theo bằng chứng |
| --- | --- | --- |
| NFR-01 · p95 live đầu cuối ≤ 5 s | S3.08 có 24 mẫu độ trễ đoạn tới CDN, trung vị 1,2 s và lớn nhất 4,2 s. | Còn thiếu phép đo từ màn hình phát tới màn hình xem. |
| NFR-02 · p95 replay ≤ 3 phút | D1 quan sát khoảng 120 s từ dừng phát tới lúc replay xem được. Giờ cao điểm đo p95 134 s tới trạng thái `RECORDED`. | Có bằng chứng cho D1, thiếu phân vị đo bằng việc phát được media. |
| NFR-03 · Buổi 60 phút, p95 tới `READY` ≤ 25 phút | D1 ghi thời gian xử lý 7 phút 05 giây cho buổi 51 phút. | Khác độ dài buổi và cỡ mẫu. |
| NFR-04 · 20 bản ghi khoảng 10 phút, p95 ≤ 30 phút | Lượt dồn có 20/20 thành công, p95 181,2 s. Hai lượt rải vượt khung gửi 5 phút, các lượt đều ở dev. | Đạt về thời gian xử lý và số execution. Quy trình lặp có sai khác với SRS 8.1. |
| NFR-05 · Ba luồng thật khoảng 10 phút | Giờ cao điểm có 20 buổi `READY`. Ở lượt sau, 10/20 luồng có báo `STARVING`. | Có bằng chứng bổ sung ở quy mô lớn hơn, điều kiện phát khác kịch bản SRS. |
| NFR-06 · Co giãn FFmpeg theo việc | Lượt dồn theo dõi 0 → 20 → 0 task và p95 chờ task 21,5 s. | Đạt ở tải đã đo. |
| NFR-07 · 200 VU/5 phút, p95 ≤ 500 ms, lỗi < 1% | 0 lỗi, p95 584 ms. CDK hiện là 1–6 task theo CPU và số request. | Đạt ngưỡng lỗi, chưa đạt ngưỡng p95 ở lượt 5 phút. |
| NFR-08/09 · Phục hồi và chống trùng | Redrive FFmpeg tới `READY` sau khoảng 125,2 s; gửi lặp sự kiện giữ nguyên số execution, Transcribe job, đoạn và chương. | Đạt cho các ca kiểm đã nêu. Còn thiếu đối chiếu toàn vẹn S3 và Redrive các bước còn lại. |
| NFR-10 · Đối soát trong 20 phút từ dừng phát | E2(c) quan sát pipeline chạy sau 138 s tính từ lúc API kết thúc buổi. | Đã chứng minh đường phục hồi trong ca thử; mốc đo khác SRS. |
| NFR-11 · Polling và p95 đồng bộ ≤ 5 s | Web trì hoãn lượt poll tiếp theo 3 s khi còn theo dõi buổi. | Có cấu hình, thiếu đo từ RDS tới giao diện. |
| NFR-12–14 · Live/replay, IAM, mạng và mã hóa | Live/replay 13/13, mạng/mã hóa 11/11, mô phỏng IAM khớp 44/45 và 8/8 lời gọi thật ngoài quyền bị từ chối. | Có kết quả theo từng nhóm. IAM còn một đối chứng cần xác nhận. |
| NFR-15 · Quan sát và cảnh báo | Có CloudWatch, SNS và các nguồn log. Metric cảnh báo ghi hình và đường đi lỗi Lambda cần kiểm riêng. | Đạt một phần theo cấu hình và bằng chứng hiện có. |
| NFR-16 · Ngân sách đồ án dưới 150 USD | Nhóm ghi nhận 7,14 USD tới 14/11, đã được credit bù. | Thiếu chi phí cả kỳ để chốt trần ngân sách. |
| NFR-17 · Tái tạo môi trường và tự deploy | Synth offline 5 stack. Push `main` chạy diff, deploy qua thao tác riêng. | Tự deploy khi merge chưa khớp SRS; D4 chưa có bằng chứng hoàn tất. |
| NFR-18 · Chất lượng AI | Có bộ 5 bài và 25 câu hỏi mẫu, bảng chấm còn trống. | Chưa có kết quả nghiệm thu. |

[SRS mục 4 và 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Đối chiếu hiện thực và nghiệm thu](doi-chieu-srs-kien-truc.md) · [Hồ sơ NFR-18](../scripts/out/nfr18/bang-cham.md)

## Chương 7. Kết luận và hướng phát triển

### 7.1 Kết quả đạt được

SyncStream hiện thực quy trình từ phát theo lớp đến bản ghi xem lại có bản ghi lời, chương và tìm kiếm theo mốc. Kết quả cloud rõ nhất là lượt dồn 20 bản ghi với Fargate task tăng lên 20 rồi về 0, khả năng Redrive khi tách âm thanh lỗi và khả năng phục hồi khi thiếu sự kiện. E3 cho thấy quyền live/replay được áp dụng và RDS nằm trong mạng riêng. S3.08 bổ sung bằng chứng về năm mức chất lượng cho live và bản ghi một mảnh đã thử. [E1–E3 và S3.08](#chương-6-thực-nghiệm-năng-lực-đáp-ứng-và-chi-phí)

### 7.2 Hạn chế và các điểm lệch tài liệu

| Tham chiếu | Trạng thái dùng trong báo cáo |
| --- | --- |
| SRS 2.2, 6.5 và Kiến trúc 4, 6 | Bedrock/Haiku 4.5 là mặc định. API gọi Bedrock trực tiếp cho tìm kiếm và hỏi đáp. API LLM ngoài là đường dự phòng của Lambda summarize. [Cấu hình CDK](../infra/syncstream_infra/config.py) · [AppStack](../infra/syncstream_infra/app_stack.py) |
| SRS 7 và Kiến trúc 2, 4 | `BASIC` mô tả cấu hình cũ. Nhánh hiện tại mặc định `ADVANCED_HD` cho kênh mới. Hồ sơ S3.08 có bằng chứng cho ABR ở live và bản ghi một mảnh; playlist nhiều mảnh hiện là một rendition. [Tích hợp IVS](../backend/app/aws.py) · [Ghép HLS](../frontend/src/lib/hlsStitch.ts) |
| Kiến trúc 5.1–5.3 | CIDR thật trong CDK là `10.20.0.0/16`; workload dùng `AppSg` chung. Quyền IVS của API và reconciler giới hạn tài khoản/vùng nhưng policy chưa ràng buộc tài nguyên theo tag. OAC của bucket ghi hình giới hạn distribution trong cùng tài khoản. Quyền ghi Transcribe trên `derived/*` rộng hơn riêng `transcribe.json`. [Network](../infra/syncstream_infra/network.py) · [App](../infra/syncstream_infra/app_stack.py) · [Data](../infra/syncstream_infra/data.py) · [Pipeline](../infra/syncstream_infra/pipeline.py) |
| SRS 6.3 | Input thực thi có thêm danh sách `recording_prefixes` theo thứ tự. [Hợp đồng pipeline](../pipeline/README.md) |
| SRS NFR-07 và Kiến trúc 6 | Cấu hình hiện tại là 1–6 task theo CPU và request. Lượt 5 phút đúng quy mô 200 VU chưa đạt p95, dù lượt 200 VU dài hơn đạt ngưỡng. [CDK App](../infra/syncstream_infra/app_stack.py) · [k6 5 phút](../scripts/out/k6-5phut-report.json) |
| SRS NFR-17 và Kiến trúc 4, 5.5 | Merge kích hoạt CI và diff; triển khai có bước phê duyệt thủ công. Chưa có bằng chứng hoàn tất D4 và các khoản giữ lại cần được tính khi đo dọn môi trường. [Deploy workflow](../.github/workflows/deploy.yml) · [CDK App](../infra/syncstream_infra/app_stack.py) |

[Bảng đối chiếu SRS và kiến trúc đầy đủ](doi-chieu-srs-kien-truc.md)

### 7.3 Hướng phát triển

Ưu tiên thử lại API đúng kịch bản 200 VU trong 5 phút trên cấu hình mới, rồi kiểm chứng riêng kịch bản lớp vào đồng thời ở quy mô dự báo. Bổ sung phép đo đầu cuối cho live, replay và đồng bộ UI theo mốc trong SRS. Với hậu kỳ, hoàn tất các ca cảnh báo ghi hình, lỗi Lambda, Redrive còn thiếu và đối chiếu bản ghi gốc trước/sau. Bảng chấm 5 bài của NFR-18 cung cấp tập dữ liệu để đánh giá chất lượng nhận dạng và độ đúng của nội dung AI. [SRS mục 4 và 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Ca thử và hồ sơ chấm](../scripts/THUC-NGHIEM.md)

## Tài liệu tham khảo và phụ lục

1. Nhóm SyncStream, *Đặc tả yêu cầu phần mềm v1.1*. [SRS](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)
2. Nhóm SyncStream, *Kiến trúc cloud trên AWS v1.1*. [Kiến trúc](<SyncStream — Kiến trúc cloud trên AWS.md>)
3. Nhóm SyncStream, *Dự đoán lưu lượng, năng lực đáp ứng và chi phí*, gồm kết quả S3.08 ngày 28/11/2026. [Lưu lượng và chi phí](luu-luong-va-chi-phi.md)
4. Nhóm SyncStream, *Chạy thực nghiệm E1–E3, k6 và bảng chấm NFR-18*. [Quy trình](../scripts/THUC-NGHIEM.md)

| Phụ lục | Hồ sơ |
| --- | --- |
| A · Yêu cầu và hợp đồng | [Ma trận đối chiếu](doi-chieu-srs-kien-truc.md) · [OpenAPI](../backend/openapi.json) |
| B · Thực nghiệm | [E1](../scripts/out/e1-1119-1924-report.json) · [E2](../scripts/out/e2-log.jsonl) · [E3](../scripts/out/e3-results.json) · [k6 5 phút](../scripts/out/k6-5phut-report.json) · [Giờ cao điểm](../scripts/out/peak20.json) |
| C · Tái lập và đánh giá | [Mã nguồn](../README.md) · [CDK](../infra/README.md) · [Số liệu chi phí](luu-luong-va-chi-phi.md) · [Bảng chấm NFR-18](../scripts/out/nfr18/bang-cham.md) |
