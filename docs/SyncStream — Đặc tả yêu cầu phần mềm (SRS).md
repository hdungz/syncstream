# SyncStream — Đặc tả yêu cầu phần mềm (SRS)

Nov 2, 2026 · @dung

SyncStream là nền tảng livestream lớp học trên AWS, tự động biến mỗi buổi học thành tài liệu xem lại có bản ghi lời tiếng Việt, tóm tắt, chia chương và tìm kiếm, bấm vào đâu thì video nhảy tới đúng thời điểm đó. **Phiên bản 1.1**: tinh gọn phạm vi, đổi pipeline sang Step Functions Redrive và Fargate chạy theo việc, bỏ các tính năng không phục vụ MVP. Thay đổi so với v1.0 ở mục 10. Kiến trúc triển khai ở [SyncStream — Kiến trúc cloud trên AWS](https://claude.ai/artifact/SV1XrmugMcV5XDbmnDrYQ6).

## 1. Đặt vấn đề

Lớp học trực tuyến thường ghép hai công cụ rời nhau: một công cụ họp video để dạy trực tiếp và một file ghi hình dài 60–90 phút để xem lại. File ghi hình gần như không dùng được để ôn bài: học sinh không biết phần nào được giảng ở phút nào và không tìm được theo nội dung.

SyncStream giải bài toán này trên AWS: giáo viên phát trực tiếp, học sinh trong lớp xem và chat; khi buổi học kết thúc, hệ thống tự tạo bản ghi lời, tóm tắt và mục lục chương có mốc thời gian, để buổi học trở thành tài liệu tra cứu được.

Ngoài bài toán chức năng, nhóm đặt ba vấn đề hạ tầng. Đây là phần giải pháp cloud phải chứng minh bằng thực nghiệm (mục 8):

- **Cuối tiết, nhiều buổi kết thúc cùng lúc.** Việc hậu kỳ dồn cục trong vài phút. Hệ thống phải tự tăng sức xử lý theo số việc, về 0 khi hết việc và không làm hỏng buổi nào vì bị giới hạn tốc độ gọi dịch vụ.
- **Không bỏ sót buổi đã ghi hình.** Mỗi bước xử lý có thể lỗi, sự kiện từ IVS có thể đến muộn, trùng, sai thứ tự hoặc không đến. Mỗi buổi đã ghi hình phải kết thúc ở READY hoặc FAILED có lý do, chạy tiếp được từ bước lỗi, và bản ghi gốc không bao giờ bị sửa hay xóa.
- **Chỉ đúng người được xem, trong ngân sách.** Luồng trực tiếp và bản xem lại chỉ mở cho thành viên lớp bằng token và cookie có chữ ký; tổng chi phí dưới 150 USD, tính cả API LLM bên ngoài.

## 2. Mô tả tổng quan

SyncStream có ba phần: phát trực tiếp có chat, pipeline hậu kỳ tự tạo nội dung xem lại, và trang xem lại có tìm kiếm. Một buổi học (session) là đơn vị trung tâm; mỗi buổi có **một kênh IVS riêng**, một phòng chat riêng và ba trạng thái tách biệt ở mục 6.1.

### 2.1 Tác nhân

| Tác nhân | Hành động chính |
| --- | --- |
| Giáo viên | Tạo lớp, tạo buổi học, phát bằng OBS, xóa tin nhắn và ngắt kết nối người gửi trong chat |
| Học sinh | Ghi danh bằng mã lớp, xem trực tiếp, chat, xem lại theo chương và bản ghi lời, tìm kiếm, hỏi đáp về bài giảng (nếu có FR-15) |
| Nhóm vận hành | Dùng AWS Console: gán nhóm giáo viên trong Cognito, theo dõi dashboard, Redrive execution lỗi; không có giao diện admin riêng |
| Pipeline hậu kỳ | Tác nhân tự động: nhận bản ghi, tách âm thanh, chuyển giọng nói thành chữ, gọi LLM, công bố kết quả |

### 2.2 Ràng buộc

- **Thời gian:** nhóm 4 người, phần lớn mới dùng AWS. MVP chạy trên AWS trước 13/11, thực nghiệm xong trước 17/11, nộp bản hoàn thiện 20/11/2026; 21–25/11 là dự phòng vì hạn nộp là 5 ngày trước buổi bảo vệ.
- **Ngân sách:** tổng chi dưới 150 USD gồm cả AWS và API LLM bên ngoài; Budget alert ở 50, 100, 150 USD.
- **Region:** `ap-south-1` (Mumbai), tài khoản AWS `505464394550` đứng riêng (không thuộc Organization); có Amazon IVS và Amazon Transcribe tiếng Việt (`vi-VN`). Đổi từ `us-east-1` ngày 4/11 khi chuyển tài khoản.
- **AI:** tài khoản bị Amazon Bedrock đặt quota 0 cho mọi model (kiểm tra ngày 2/11) nên LLM được gọi qua API bên ngoài từ Lambda. API key lưu trong Secrets Manager; chỉ gửi văn bản bản ghi lời, không gửi video hay âm thanh.
- **Nguyên tắc thiết kế:** ưu tiên dịch vụ managed, không tự xây chức năng AWS đã có, không thêm dịch vụ chỉ để kiến trúc trông phức tạp.
- **Hạ tầng:** hạ tầng tĩnh tạo bằng AWS CDK (Python, thư mục `infra/`, 5 stack), gắn tag `project` và `stage`; tài nguyên động của ứng dụng (kênh IVS, stream key, phòng chat) do backend tạo và dọn.
- **Phạm vi chấm điểm:** dùng các dịch vụ đã học (VPC, EC2, ECS, ELB, Auto Scaling, Lambda, RDS, S3, CloudFront, IAM, CloudWatch) và bổ sung dịch vụ ngoài chương trình khi có lý do cụ thể.

### 2.3 Giả định

- Demo mô phỏng một trường với tối đa 20 buổi kết thúc gần nhau; mỗi buổi dài 10–60 phút.
- Ngôn ngữ giảng dạy là tiếng Việt.
- Thử nghiệm tải hậu kỳ dùng bản ghi có sẵn (bài giảng nhóm tự quay hoặc bài giảng có giấy phép dùng lại); dữ liệu người dùng là dữ liệu tổng hợp.
- Chất lượng bản ghi lời và nội dung AI được đánh giá thủ công trên tập mẫu (NFR-18), không cam kết độ chính xác tuyệt đối.
- Một buổi có thể có nhiều mảnh ghi hình: OBS rớt mạng lâu hơn cửa sổ kết nối lại của IVS (60 giây) thì IVS ghi thư mục mới. Buổi vẫn tiếp tục, mọi mảnh được lưu (mục 6.1); nối các mảnh thành một bản xem lại là việc của pipeline (mục 5.5).

## 3. Yêu cầu chức năng

SyncStream v1.1 có **17 yêu cầu chức năng: 14 Must, 2 Should, 1 Could**. 14 yêu cầu Must tạo thành MVP. Should chỉ làm khi MVP đã ổn định; Could là điểm cộng nếu còn thời gian. FR-13 đổi và FR-17 thêm ngày 13/11 (CHANGELOG 27–30).

| Mã | Nhóm | Yêu cầu | Ưu tiên |
| --- | --- | --- | --- |
| FR-01 | Tài khoản | Đăng ký và đăng nhập bằng email và mật khẩu qua Cognito | Must |
| FR-02 | Tài khoản | Hai vai trò giáo viên và học sinh; mọi API kiểm tra vai trò và quyền trên đúng lớp | Must |
| FR-03 | Lớp học | Giáo viên tạo lớp; học sinh ghi danh bằng mã lớp | Must |
| FR-04 | Lớp học | Giáo viên tạo buổi học (tiêu đề, giờ dự kiến); hệ thống tạo một kênh IVS riêng tư và một phòng chat cho buổi đó | Must |
| FR-05 | Trực tiếp | Giáo viên phát bằng OBS với địa chỉ ingest và stream key riêng của buổi | Must |
| FR-06 | Trực tiếp | Học sinh đã ghi danh xem trực tiếp bằng token xem có chữ ký; người ngoài lớp hoặc không có token không xem được | Must |
| FR-07 | Trực tiếp | Chat trong buổi học; giáo viên xóa tin nhắn và ngắt kết nối người gửi | Must |
| FR-08 | Ghi hình | Buổi học tự động được ghi hình lên S3; bản ghi gốc không bị sửa hay xóa | Must |
| FR-09 | Xem lại | Thành viên lớp xem lại video qua CloudFront bằng signed cookie, ngay khi ghi hình hoàn tất và trước khi có nội dung AI | Must |
| FR-10 | Xem lại | Bản ghi lời tiếng Việt có mốc thời gian do Amazon Transcribe tạo | Must |
| FR-11 | Xem lại | LLM tạo tóm tắt và danh sách chương; mốc thời gian của chương lấy từ đoạn bản ghi lời mà LLM chọn | Must |
| FR-12 | Xem lại | Bấm một đoạn bản ghi lời hoặc một chương thì video nhảy tới đúng vị trí | Must |
| FR-13 | Tìm kiếm | Tìm từ khóa trong bản ghi lời các buổi của lớp: full-text PostgreSQL lọc các đoạn ứng viên, LLM chọn tối đa 5 khoảng thời gian thật sự nói về từ khóa và viết 1–2 câu giải thích; kết quả trả về buổi, khoảng thời gian và lời giải thích, kèm danh sách đoạn khớp chữ để dự phòng | Must |
| FR-14 | Vận hành | Pipeline hậu kỳ tự chạy khi ghi hình kết thúc, có retry, đối soát định kỳ và chạy tiếp từ bước lỗi bằng Step Functions Redrive; giao diện hiển thị trạng thái bằng polling | Must |
| FR-15 | Hỏi đáp | **Ask the Lecture:** trợ giảng AI ở cột phải trang xem lại; học sinh hỏi về nội dung một buổi, hệ thống gửi LLM các đoạn quanh vị trí đang xem, các đoạn full-text liên quan và (nếu có) khung hình video đang xem; LLM trả lời chỉ dựa trên các đoạn đó và dẫn nguồn bằng mốc thời gian; không tìm thấy bằng chứng thì trả lời là không có trong bài giảng | Should |
| FR-16 | Trực tiếp | Giáo viên phát từ trình duyệt (camera, micro, chia sẻ màn hình) bằng IVS Web Broadcast SDK | Could |
| FR-17 | Học phần | **Modules kiểu Canvas:** giáo viên tổ chức lớp thành các mục; mỗi mục có trang chữ, file tài liệu, đường dẫn, buổi học và bài tập. Bài tập có đề, hạn nộp, điểm tối đa; học sinh nộp chữ hoặc file, giáo viên chấm điểm và nhận xét. Lớp chưa có mục thì trang chủ lớp nhóm buổi học theo tuần | Should |

Quy tắc cho FR-13 (tìm kiếm có LLM):

- Full-text PostgreSQL lấy 12 đoạn khớp tốt nhất trong lớp (chỉ cần khớp một từ; đoạn chứa nguyên cụm hoặc các từ liền nhau xếp trước), kèm đoạn liền trước và liền sau; không dùng vector database.
- LLM chỉ được trỏ tới mã buổi và mã đoạn đã gửi; API bỏ khoảng trỏ sai và lấy `start_s`, `end_s` từ RDS.
- LLM lỗi hoặc quá 20 giây: vẫn trả danh sách đoạn khớp chữ (`ai_status = unavailable`). Kết quả giữ 10 phút trong bộ nhớ API theo lớp, câu tìm và danh sách đoạn ứng viên.

Quy tắc cho FR-15:

- Truy xuất bằng full-text PostgreSQL trong phạm vi một buổi, cộng các đoạn quanh vị trí đang xem; không dùng vector database, embedding hay reranker.
- Khung hình video do trình duyệt chụp lúc gửi câu hỏi (JPEG ≤ 1024 px, ≤ 1,5 MB), chỉ gửi LLM để đọc bảng, slide, công thức; không lưu lại, không ghi log.
- LLM không tự tạo mốc thời gian. LLM chỉ được trích các mã đoạn đã gửi kèm; backend kiểm tra mã đoạn và lấy mốc thời gian từ dữ liệu của đoạn.
- Không có đoạn nào vượt ngưỡng liên quan thì backend trả lời "không tìm thấy trong bài giảng" mà không gọi LLM; LLM trả lời thiếu dẫn nguồn hợp lệ cũng bị coi là không tìm thấy.

## 4. Yêu cầu phi chức năng

18 yêu cầu dưới đây đều là **mục tiêu dự kiến, chưa đo**. Lần đo đầu tiên ngày 15/11, chốt số ngày 17/11; chỉ tiêu nào đổi sau khi đo sẽ ghi rõ lý do trong báo cáo.

| Mã | Nhóm | Yêu cầu | Chỉ tiêu dự kiến | Cách kiểm chứng |
| --- | --- | --- | --- | --- |
| NFR-01 | Hiệu năng | Độ trễ trực tiếp thấp | p95 ≤ 5 giây từ màn hình phát tới màn hình xem | Quay cùng lúc đồng hồ trên màn hình phát và màn hình xem, 20 lần đo |
| NFR-02 | Hiệu năng | Video xem lại có sớm | p95 ≤ 3 phút **từ lúc giáo viên dừng phát** tới lúc video xem lại phát được, gồm cả cửa sổ kết nối lại của IVS | Ghi giờ bấm dừng trong OBS; script gọi API xem lại mỗi 5 giây tới khi phát được đoạn đầu tiên |
| NFR-03 | Hiệu năng | Nội dung AI có trong thời gian chấp nhận được | Buổi 60 phút: p95 ≤ 25 phút từ lúc giáo viên dừng phát tới READY, khi hệ thống không có việc khác | Thời gian từng bước lấy từ lịch sử execution Step Functions |
| NFR-04 | Mở rộng | Chịu đợt cuối tiết (thử nghiệm E1, dùng bản ghi có sẵn) | 20 bản ghi 10 phút đưa vào trong 5 phút: 20/20 buổi kết thúc ở READY, không buổi nào FAILED vì bị giới hạn tốc độ sau retry; báo cáo p50 và p95 tổng thời gian, mục tiêu p95 ≤ 30 phút | Script E1; lịch sử execution; log trạng thái task ECS |
| NFR-05 | Mở rộng | Nhiều buổi phát thật kết thúc gần nhau | 3 buổi phát thật 10 phút kết thúc trong vòng 2 phút: cả 3 có bản xem lại và READY | 3 máy chạy OBS hoặc ffmpeg phát cùng lúc |
| NFR-06 | Mở rộng | Sức xử lý tách âm thanh co giãn theo việc | Mỗi buổi cần tách âm thanh có một Fargate task riêng, tới giới hạn quota vCPU của tài khoản; 0 task khi không có việc; task bắt đầu chạy trong ≤ 2 phút | Đếm task đồng thời từ log sự kiện ECS Task State Change |
| NFR-07 | Mở rộng | API chịu lúc cả lớp vào cùng lúc | 200 người dùng ảo trong 5 phút (lấy token xem, token chat, polling trạng thái): p95 ≤ 500 ms, lỗi < 1%; ECS service 1–3 task theo CPU 60% | k6; metric ALB và ECS |
| NFR-08 | Chịu lỗi | Không bỏ sót buổi đã ghi hình | Mọi buổi có `recording_status = RECORDED` kết thúc ở READY hoặc FAILED kèm `failed_step` và lỗi; buổi FAILED chạy tiếp thành công bằng Redrive sau khi sửa nguyên nhân; bản ghi gốc không bị sửa hay xóa | Thử nghiệm E2; đối chiếu bảng `session` với S3 và lịch sử execution |
| NFR-09 | Chịu lỗi | Sự kiện trùng, sai thứ tự hoặc chạy lại không tạo dữ liệu trùng | Gửi trùng sự kiện kết thúc ghi hình chỉ tạo một execution; Redrive hoặc chạy lại một bước không tạo đoạn bản ghi lời, chương hay job Transcribe trùng | Thử nghiệm E2; đếm bản ghi trong RDS |
| NFR-10 | Chịu lỗi | Thiếu sự kiện IVS vẫn không bỏ sót buổi | Job đối soát phát hiện buổi kẹt và khởi động pipeline trong ≤ 20 phút sau khi giáo viên dừng phát | Thử nghiệm E2: tắt rule EventBridge rồi phát một buổi |
| NFR-11 | Hiệu năng | Trạng thái hiển thị gần thời gian thực bằng polling | Client hỏi trạng thái mỗi 3 giây khi buổi chưa ở trạng thái cuối; p95 ≤ 5 giây từ lúc trạng thái đổi trong RDS tới lúc giao diện hiển thị | So mốc thời gian ghi trong RDS với mốc phía client |
| NFR-12 | Bảo mật | Chỉ thành viên lớp được xem | Kênh IVS ở chế độ cần xác thực, token xem ký bằng khóa riêng, hết hạn sau 10 phút; bản xem lại qua CloudFront cần signed cookie đúng thư mục của buổi; không có cách xem nào chỉ dựa vào việc giấu URL | Thử nghiệm E3 |
| NFR-13 | Bảo mật | Thành phần nội bộ không lộ ra internet, quyền tối thiểu | RDS và task ở private subnet, không có địa chỉ công khai; mỗi thành phần một IAM role riêng chỉ có đúng quyền cần dùng | Thử nghiệm E3: kết nối từ ngoài thất bại; thao tác ngoài quyền nhận AccessDenied |
| NFR-14 | Bảo mật | Mã hóa và bí mật | Client ↔ CloudFront qua HTTPS; S3 mã hóa SSE-S3; RDS mã hóa lưu trữ bằng key do AWS quản lý và bật TLS; API key LLM và khóa ký nằm trong Secrets Manager, không nằm trong code | Kiểm tra cấu hình và repo |
| NFR-15 | Quan sát | Theo dõi và bắt lỗi được | Dashboard có execution theo trạng thái, thời gian từng bước, số task tách âm thanh, lỗi và throttle của Lambda, p95 và 5xx của API; cảnh báo khi có execution FAILED, DLQ khác 0, đối soát gặp buổi kẹt; log có `session_id` | Kiểm tra trong E1 và E2 |
| NFR-16 | Chi phí | Nằm trong ngân sách | Tổng < 150 USD, báo cáo tách chi phí AWS và chi phí API LLM; ước tính chi phí mỗi giờ học từ đơn giá và số phút thực dùng | Cost Explorer theo tag; trang billing của nhà cung cấp LLM |
| NFR-17 | Vận hành | Hạ tầng tái tạo được, triển khai tự động | AWS CDK dựng một môi trường disposable riêng trong ≤ 30 phút và destroy sạch môi trường đó; merge vào `main` tự build và deploy | Apply rồi destroy môi trường thử; merge thử một PR |
| NFR-18 | Chất lượng AI | Nội dung tự sinh dùng được | Trên 5 bài giảng mẫu: bản ghi lời có tỉ lệ lỗi từ ước lượng ≤ 25% trên 3 đoạn 2 phút mỗi bài; tóm tắt được 2 người chấm độc lập từ 3/5 trở lên; ≥ 80% chương bắt đầu lệch ≤ 60 giây so với ranh giới người chấm. Nếu có FR-15: 20 câu hỏi có đáp án trong bài, ≥ 70% trả lời đúng với dẫn nguồn hợp lệ; 5 câu không có trong bài, 5/5 trả lời không tìm thấy | Bảng chấm thủ công đính kèm báo cáo |

## 5. Luồng nghiệp vụ chính

Luồng quan trọng nhất là từ lúc giáo viên dừng phát tới lúc có nội dung xem lại: mỗi buổi đã ghi hình phải tới READY hoặc FAILED có lý do, không buổi nào bị bỏ quên.

### 5.1 Buổi học trực tiếp

1. Giáo viên tạo buổi học. API tạo một kênh IVS riêng tư gắn cấu hình ghi hình ra S3 và một phòng IVS Chat, lưu buổi với `session_status = SCHEDULED`.
2. Giáo viên mở trang phát, API trả địa chỉ ingest và stream key của kênh. Giáo viên phát bằng OBS.
3. IVS phát sự kiện bắt đầu luồng và bắt đầu ghi hình; buổi chuyển sang `LIVE`, `recording_status = RECORDING`.
4. Học sinh mở trang buổi học. API kiểm tra ghi danh rồi cấp token xem và token chat ngắn hạn.
5. Học sinh chat; giáo viên xóa tin nhắn hoặc ngắt kết nối người gửi.
6. OBS rớt mạng hay giáo viên dừng phát giữa chừng không kết thúc buổi: buổi vẫn `LIVE`, học sinh thấy "giáo viên đang mất kết nối" và xem tiếp khi OBS phát lại. Giáo viên bấm **Kết thúc buổi học**: API ngắt luồng, xóa stream key, buổi chuyển sang `ENDED`. Phòng chat đóng với học sinh.

### 5.2 Tạo nội dung xem lại

1. Khi cửa sổ kết nối lại hết hạn, IVS hoàn tất bản ghi trên S3 và phát sự kiện kết thúc ghi hình. Buổi chuyển sang `recording_status = RECORDED`; từ lúc này video xem lại đã phát được (FR-09).
2. Lambda dispatcher khởi động một execution Step Functions có tên cố định theo buổi; buổi chuyển sang `processing_status = PROCESSING`.
3. `EXTRACT_AUDIO`: một Fargate task chạy ffmpeg tách âm thanh từ bản ghi HLS rồi dừng.
4. `TRANSCRIBE`: Transcribe batch tiếng Việt tạo bản ghi lời; Lambda chia thành các đoạn khoảng 30 giây có mốc thời gian.
5. `SUMMARIZE`: Lambda gọi API LLM một lần để lấy tóm tắt và chương, kiểm tra cấu trúc.
6. `PUBLISH`: Lambda ghi đoạn bản ghi lời, tóm tắt và chương vào RDS; buổi chuyển sang `READY`.
7. Bước nào lỗi thì tự thử lại theo chính sách retry của bước. Hết lượt thử, execution dừng ở trạng thái FAILED tại đúng bước đó; buổi chuyển sang `processing_status = FAILED` kèm `failed_step` và cảnh báo được gửi đi. Nhóm vận hành sửa nguyên nhân rồi Redrive execution trên AWS Console; execution chạy tiếp từ bước lỗi. Video xem lại vẫn dùng được trong suốt thời gian này.

### 5.3 Xem lại và tìm kiếm

1. Học sinh mở buổi đã qua. API kiểm tra ghi danh rồi đặt signed cookie của CloudFront cho đúng thư mục bản ghi của buổi, với thuộc tính `Path=/ivs/v1/{account_id}/{channel_id}/` để mở nhiều buổi ở nhiều tab không ghi đè cookie của nhau. Web và HLS cùng một domain CloudFront nên trình phát tự gửi cookie.
2. Trang xem lại hiển thị video, tóm tắt, mục lục chương và bản ghi lời chạy theo video. Bấm chương hoặc đoạn nào thì video nhảy tới đó.
3. Học sinh tìm từ khóa trong phạm vi lớp; kết quả là các khoảng thời gian do LLM chọn (buổi, từ phút nào đến phút nào, bài giảng nói gì về từ khóa), bên dưới là các đoạn khớp chữ; bấm vào thì mở đúng chỗ trong video.
4. Trong lúc buổi đang xử lý, trang hỏi trạng thái mỗi 3 giây và tự hiện nội dung khi READY.

### 5.4 Ask the Lecture (FR-15, Should)

1. Trang xem lại chia hai cột: video, mục lục chương, tóm tắt, bản ghi lời bên trái; trợ giảng AI cố định bên phải (màn hình hẹp: dưới video). Trợ giảng hiện vị trí đang xem.
2. Học sinh nhập câu hỏi. Web gửi kèm vị trí đang xem (`position_s`), tối đa 4 lượt hỏi đáp trước và, nếu bật "Gửi kèm khung hình đang xem", ảnh khung hình chụp từ trình phát.
3. API bỏ từ dừng (so trên chữ có dấu), tìm tối đa 5 đoạn liên quan của buổi bằng full-text (`ts_rank_cd`) kèm đoạn liền sau; câu hỏi nối tiếp tìm thêm bằng câu hỏi trước. Lấy thêm các đoạn từ 90 giây trước tới 20 giây sau vị trí đang xem.
4. Không có đoạn nào (và không có vị trí đang xem): trả lời "không tìm thấy trong bài giảng", không gọi LLM.
5. Có đoạn: API gọi LLM trên Bedrock trực tiếp (không qua Lambda), gửi tóm tắt, mục lục, các đoạn kèm mã đoạn, lịch sử và ảnh. LLM trả lời và trích mã đoạn, hoặc báo không đủ thông tin.
6. API kiểm tra mã đoạn có nằm trong các đoạn đã gửi, gắn mốc thời gian từ RDS rồi trả về; bấm dẫn nguồn thì video nhảy tới đoạn đó. LLM lỗi: API trả 503, web cho hỏi lại.

### 5.5 Lỗi ghi hình và giới hạn đã biết

- IVS báo lỗi bắt đầu hoặc kết thúc ghi hình: buổi chuyển sang `recording_status = RECORDING_FAILED` và cảnh báo được gửi. Hệ thống **không khôi phục được phần video IVS chưa ghi**; phần đã ghi (nếu có) giữ nguyên trên S3 để kiểm tra thủ công, pipeline không tự chạy.
- Giáo viên mất kết nối lâu hơn cửa sổ kết nối lại (60 giây): IVS ghi thêm một mảnh mới. Buổi không kết thúc; mọi mảnh được lưu trong `session_recordings`, pipeline nối chúng thành một bản xem lại (playlist HLS có đánh dấu chỗ nối). Giáo viên quên bấm kết thúc: reconciler tự kết thúc buổi sau 30 phút không có luồng.

  OBS phải phát 720p, 30 fps, CBR khoảng 2.500 kbps: kênh loại BASIC giới hạn 3,5 Mbps, vượt mức này IVS ngắt luồng sau khoảng 1 giây (phát thử 7/11 với 1080p60 6 Mbps bị ngắt liên tục).

### 5.6 Học phần và bài tập (FR-17, Should)

1. Giáo viên thêm mục (ví dụ "Thông tin chung", "Tuần 1"), đổi tên, đổi thứ tự, xóa. Mỗi mục chứa các dòng: trang chữ, file, đường dẫn, buổi học của lớp, bài tập; dòng đổi thứ tự hoặc chuyển sang mục khác được.
2. Tải file: web xin API một URL PUT ký sẵn 15 phút (ký cả Content-Type và Content-Length) rồi tải thẳng lên bucket tài liệu; API kiểm key thuộc đúng lớp và đã tải lên xong rồi mới lưu. Giới hạn 50 MB; chỉ PDF, Word, PowerPoint, Excel, ZIP, IPYNB, CSV, TXT, MD, PNG, JPG.
3. Học sinh mở bài tập, nộp chữ hoặc file (một bài mỗi học sinh; nộp lại thì thay bài cũ và xóa điểm cũ). Nộp sau hạn được đánh dấu nộp muộn.
4. Giáo viên xem danh sách bài nộp, tải file, chấm điểm (không vượt điểm tối đa) và nhận xét; học sinh thấy điểm, nhận xét ở trang bài tập và trạng thái ở trang chủ lớp.
5. Tải file về: API cấp URL GET ký sẵn 15 phút. Học sinh chỉ tải được file bài nộp của chính mình. Xóa mục, dòng hoặc nộp lại thì xóa file cũ trên S3.

## 6. Hợp đồng dữ liệu và giao tiếp

Đây là hợp đồng v1.1 giữa các phần, do Lead giữ. Muốn sửa phải mở PR và báo cả nhóm. Sự kiện có thể đến trùng hoặc sai thứ tự; bên nhận phải xử lý được cả hai.

### 6.1 Trạng thái buổi học

Mỗi buổi có ba cột trạng thái độc lập. Mỗi cột chỉ tiến theo bảng; cập nhật luôn kèm điều kiện trạng thái hiện tại, nên sự kiện trùng không đổi gì và sự kiện đến muộn không kéo trạng thái lùi lại. Một cột được nhảy qua giá trị giữa khi sự kiện bị thiếu, ví dụ reconciler đưa thẳng buổi từ SCHEDULED sang ENDED và từ NONE sang RECORDED khi tìm thấy bản ghi hoàn tất trên S3.

| Cột | Giá trị và chuyển tiếp | Do ai cập nhật |
| --- | --- | --- |
| `session_status` | `SCHEDULED` → `LIVE` (lần đầu bắt đầu luồng) → `ENDED` (giáo viên bấm kết thúc, hoặc reconciler sau 30 phút không có luồng). Mất tín hiệu không đổi cột này; cột `stream_online` cho biết OBS đang có tín hiệu hay không | Dispatcher (`LIVE`, `stream_online`), API kết thúc buổi, reconciler |
| `recording_status` | `NONE` → `RECORDING` (mảnh đầu tiên bắt đầu ghi) → `RECORDED` khi buổi đã `ENDED`, không còn mảnh nào đang ghi và có ít nhất một mảnh tốt; `RECORDING` → `RECORDING_FAILED` khi mọi mảnh đều lỗi | Dispatcher, reconciler |
| `processing_status` | `NOT_STARTED` → `PROCESSING` → `READY`; `PROCESSING` → `FAILED` (execution lỗi); `FAILED` → `PROCESSING` (Redrive) | Dispatcher, Lambda publish, Lambda đồng bộ trạng thái |

Pipeline chỉ chạy khi `recording_status = RECORDED`. Bảng `session` lưu thêm `channel_arn`, `chat_room_arn`, `recording_prefix` (mảnh đầu tiên), `execution_arn`, `failed_step`, `failure_reason`, `stream_online`, `stream_state_at` và mốc thời gian của từng lần đổi trạng thái (dùng cho NFR-02, NFR-03, NFR-11; `live_at` là mốc đồng hồ trực tiếp). Bảng `session_recordings` lưu từng mảnh ghi hình: `session_id`, `prefix`, `status` (`RECORDING`, `ENDED`, `FAILED`), `started_at`, `ended_at`.

### 6.2 Sự kiện IVS và cách xử lý

| Sự kiện EventBridge | Xử lý |
| --- | --- |
| `IVS Stream State Change`, `Stream Start` | `session_status` → `LIVE` nếu còn `SCHEDULED` (đặt `live_at`); `stream_online` → true |
| `IVS Stream State Change`, `Stream End` | `stream_online` → false; **không** đổi `session_status`. Sự kiện cũ hơn `stream_state_at` hoặc đến sau khi buổi `ENDED` bị bỏ qua |
| `IVS Recording State Change`, `Recording Start` | `recording_status` → `RECORDING` nếu còn `NONE`; thêm một dòng `session_recordings` trạng thái `RECORDING` |
| `IVS Recording State Change`, `Recording End` | Đóng mảnh (`ENDED`); nếu buổi đã `ENDED` và không còn mảnh mở: `recording_status` → `RECORDED`, lưu `recording_prefix` của mảnh đầu tiên, khởi động execution |
| `IVS Recording State Change`, `Recording Start Failure` hoặc `Recording End Failure` | Đóng mảnh (`FAILED`); cảnh báo. Khi chốt buổi mà không có mảnh tốt nào: `recording_status` → `RECORDING_FAILED` |
| `Step Functions Execution Status Change` | `RUNNING` → `PROCESSING`; `FAILED`, `TIMED_OUT`, `ABORTED` → `FAILED` kèm `failed_step` lấy từ lịch sử execution; `SUCCEEDED` → xác nhận `READY` |

Buổi được tìm theo ARN kênh trong sự kiện (mỗi buổi một kênh). Một mảnh đã đóng không mở lại khi `Recording Start` đến muộn. Khi giáo viên bấm kết thúc sau lúc mảnh cuối đã đóng, API tự chốt `RECORDED` bằng cùng câu SQL với dispatcher và cũng phải khởi động execution.

### 6.3 Execution Step Functions

Tên execution: `ss-{session_id}`. Với workflow Standard, gọi `StartExecution` cùng tên và cùng input khi execution đang chạy trả về chính execution đó; execution đã kết thúc hoặc input khác thì báo `ExecutionAlreadyExists`, dispatcher và reconciler coi là đã xử lý. Vì vậy sự kiện đến hai lần hoặc reconciler khởi động lại vẫn chỉ có một execution cho mỗi buổi. Redrive chạy tiếp chính execution đó, nhưng chỉ trong **14 ngày** sau khi nó dừng và luôn dùng **định nghĩa state machine cũ**. Sửa lỗi bằng cách đổi state machine, hoặc quá 14 ngày, thì chạy execution mới tên `ss-{session_id}-r{n}` (tên cũ bị khóa 90 ngày) và cập nhật `execution_arn`; reconciler không tự làm việc này. Input:

```json
{
  "session_id": "6f1c2e0a-…",
  "recording_prefix": "ivs/v1/{account_id}/{channel_id}/2026/11/12/9/0/{recording_id}/",
  "language": "vi-VN"
}
```

### 6.4 Cấu trúc S3

Một bucket ghi hình riêng tư, chặn mọi truy cập công khai, mã hóa SSE-S3:

```
ivs/v1/{account_id}/{channel_id}/{yyyy}/{m}/{d}/{h}/{mm}/{recording_id}/   ← bản ghi gốc do IVS ghi, chỉ đọc với mọi role của nhóm
    events/recording-started.json, recording-ended.json
    media/hls/…  (playlist và các đoạn video)
derived/{session_id}/
    audio.m4a          ← EXTRACT_AUDIO
    transcribe.json    ← output gốc của Transcribe
    transcript.json    ← TRANSCRIBE (đã chia đoạn)
    summary.json       ← SUMMARIZE
(log chat của IVS Chat không nằm ở bucket này: ghi vào CloudWatch Logs /syncstream/{stage}/ivs-chat)
test-recordings/{n}/…  ← chỉ ở môi trường test: bản ghi có sẵn cho thực nghiệm E1
```

Bucket tài liệu riêng (FR-17), riêng tư, SSE-S3, chỉ HTTPS, CORS chỉ cho PUT từ domain CloudFront:

```
materials/{class_id}/{uuid}/{tên file bỏ dấu}                                 ← tài liệu, file đề bài
submissions/{class_id}/{item_id}/{user_sub}/{uuid}/{tên file bỏ dấu}          ← bài nộp
```

Mỗi bước ghi đè đúng file của mình dưới `derived/{session_id}/`, nên chạy lại một bước cho cùng kết quả và không chạm bản ghi gốc. Toàn bộ `derived/` tạo lại được từ bản ghi gốc. Đường dẫn bản ghi gốc phải xác nhận lại bằng một lần ghi thử (mục 9).

### 6.5 Bản ghi lời và nội dung AI

`transcript.json`, mỗi đoạn khoảng 30 giây, ghép từ các câu của Transcribe:

```json
{
  "session_id": "6f1c2e0a-…",
  "duration_s": 3605.2,
  "chunks": [
    { "no": 0, "start_s": 0.0, "end_s": 29.8, "text": "Hôm nay chúng ta học về đệ quy…" }
  ]
}
```

LLM nhận danh sách đoạn dạng `[no] text` và trả `summary.json`:

```json
{
  "summary": "Buổi học giới thiệu đệ quy…",
  "chapters": [
    { "title": "Định nghĩa đệ quy", "start_chunk": 0 },
    { "title": "Ví dụ giai thừa", "start_chunk": 14 }
  ]
}
```

Lambda `SUMMARIZE` kiểm tra trước khi lưu: có tóm tắt, 3–12 chương, `start_chunk` là mã đoạn có thật, tăng dần và chương đầu bắt đầu từ đoạn 0. Sai cấu trúc thì gọi lại model, tính vào lượt thử của bước. Lambda `PUBLISH` đổi `start_chunk` thành `start_s` của đoạn tương ứng.

Ask the Lecture (FR-15): client gửi `{"question": "…", "position_s": 750.0, "history": [{"question": "…", "answer": "…"}], "frame": {"format": "jpeg", "data": "<base64>"}}` (ba trường sau không bắt buộc). API gửi LLM các đoạn dạng `[no mm:ss] text`; LLM trả `{"answer": "…", "cited_chunks": [12, 13]}` hoặc `{"answer": null, "cited_chunks": []}`. API trả cho client:

```json
{ "grounded": true, "answer": "…", "citations": [ { "chunk_no": 12, "start_s": 358.0 } ] }
```

Tìm kiếm (FR-13): API gửi LLM các đoạn dạng `[B1#12 07:30] text` (B1 là mã buổi trong lần gọi); LLM trả `{"moments": [{"session": "B1", "from": 12, "to": 14, "title": "…", "explanation": "…"}]}`. API trả cho client:

```json
{ "q": "cường độ điện trường", "ai_status": "ok",
  "moments": [ { "session_id": "…", "session_title": "…", "start_s": 360.0, "end_s": 450.0,
                 "title": "Công thức cường độ điện trường", "explanation": "…", "chunk_nos": [12, 13, 14] } ],
  "hits": [ { "session_id": "…", "session_title": "…", "chunk_no": 12, "start_s": 360.0, "snippet": "… <b>cường</b> <b>độ</b> …", "rank": 0.4 } ] }
```

LLM của cả tóm tắt, tìm kiếm và hỏi đáp là Claude Haiku 4.5 trên Bedrock qua inference profile `global.anthropic.claude-haiku-4-5-20251001-v1:0` (đổi bằng biến `LLM_MODEL`).

### 6.6 Danh sách API

Mọi API có tiền tố `/api`, đi qua HTTPS và cần token Cognito.

| Method | Đường dẫn | Vai trò | Chức năng |
| --- | --- | --- | --- |
| POST | `/classes` | Giáo viên | Tạo lớp |
| POST | `/classes/join` | Học sinh | Ghi danh bằng mã lớp |
| GET | `/classes` | Người đã đăng nhập | Các lớp của tôi |
| GET | `/classes/{id}/sessions` | Thành viên lớp | Danh sách buổi học |
| POST | `/classes/{id}/sessions` | Giáo viên của lớp | Tạo buổi học, kèm kênh IVS và phòng chat |
| GET | `/sessions/{id}/broadcast` | Giáo viên của lớp | Địa chỉ ingest và stream key |
| POST | `/sessions/{id}/end` | Giáo viên của lớp | Kết thúc buổi: ENDED, ngắt luồng IVS, xóa stream key; gọi lại không đổi gì. Sau đó /broadcast trả 409 |
| GET | `/sessions/{id}/playback` | Thành viên lớp | Khi LIVE: URL phát và token xem; khi RECORDED: URL bản xem lại và đặt signed cookie |
| POST | `/sessions/{id}/chat-token` | Thành viên lớp | Token chat; giáo viên có thêm quyền xóa tin và ngắt kết nối |
| GET | `/sessions/{id}` | Thành viên lớp | Thông tin buổi, ba trạng thái, tóm tắt, chương |
| GET | `/sessions/{id}/status` | Thành viên lớp | Ba trạng thái và `updated_at`; dùng cho polling mỗi 3 giây |
| GET | `/sessions/{id}/transcript` | Thành viên lớp | Các đoạn bản ghi lời có mốc thời gian |
| GET | `/classes/{id}/search?q=` | Thành viên lớp | Tìm trong bản ghi lời các buổi của lớp: khoảng thời gian do LLM chọn và đoạn khớp chữ (FR-13) |
| POST | `/sessions/{id}/ask` | Thành viên lớp | Ask the Lecture có vị trí đang xem, lịch sử và khung hình (FR-15); 422 nếu ảnh sai, 503 nếu LLM lỗi |
| GET, POST | `/classes/{id}/modules` | Thành viên lớp; tạo: giáo viên | Các mục và nội dung của lớp; tạo mục (FR-17) |
| PATCH, DELETE | `/modules/{id}` | Giáo viên của lớp | Đổi tên, đổi vị trí, xóa mục cùng nội dung |
| POST | `/modules/{id}/items` | Giáo viên của lớp | Thêm trang chữ, file, đường dẫn, buổi học hoặc bài tập |
| PATCH, DELETE | `/module-items/{id}` | Giáo viên của lớp | Sửa, đổi vị trí, chuyển mục, xóa nội dung |
| GET | `/module-items/{id}/file` | Thành viên lớp | URL tải file của nội dung (15 phút) |
| POST | `/classes/{id}/uploads` | Giáo viên (tài liệu), học sinh (bài nộp) | URL PUT ký sẵn để tải file lên bucket tài liệu |
| PUT | `/module-items/{id}/submission` | Học sinh của lớp | Nộp hoặc nộp lại bài |
| GET | `/module-items/{id}/submissions` | Giáo viên của lớp | Danh sách bài nộp |
| PATCH | `/submissions/{id}` | Giáo viên của lớp | Chấm điểm, nhận xét |
| GET | `/submissions/{id}/file` | Giáo viên hoặc chính học sinh | URL tải file bài nộp (15 phút) |

Không có API quản trị: Redrive và gán nhóm giáo viên làm trên AWS Console. Chat đi thẳng giữa trình duyệt và IVS Chat, không qua API.

## 7. Ngoài phạm vi v1.1

Các mục dưới đây bị loại chủ động để kịp hạn; báo cáo không mô tả chúng như khả năng hiện có:

- Tóm tắt cuốn chiếu trong lúc phát (FR-09 cũ); AI gom câu hỏi trùng trong chat; đánh dấu câu hỏi trong chat.
- Câu hỏi ôn tập tự sinh; giáo viên sửa nội dung AI trên giao diện.
- Tìm kiếm ngữ nghĩa bằng vector, embedding.
- Phát lại chat đồng bộ theo video (chỉ lưu log chat).
- Dashboard chi phí theo từng buổi học; giao diện admin riêng.
- WebSocket cập nhật trạng thái (thay bằng polling).
- RDS Multi-AZ, hai NAT instance, chịu mất một AZ.
- Họp video nhiều người cùng phát, ứng dụng di động, nhiều mức chất lượng video, ngôn ngữ ngoài tiếng Việt, đa Region.

## 8. Thực nghiệm, tiêu chí nghiệm thu và kịch bản demo

SyncStream đạt nghiệm thu khi 14 yêu cầu Must qua kiểm thử, ba thực nghiệm E1–E3 có số liệu và bằng chứng, và NFR-18 có bảng chấm. Yêu cầu Should hoặc Could chưa làm phải ghi rõ trong bảng nghiệm thu. Video demo nộp kèm báo cáo thể hiện cài đặt, cấu hình và test; D1, E1 và E2 là phần chính của video.

### 8.1 Ba thực nghiệm cloud

|  | E1 — Burst processing và co giãn | E2 — Phục hồi lỗi | E3 — Bảo mật |
| --- | --- | --- | --- |
| Kịch bản | 20 bản ghi HLS 10 phút tải sẵn vào `test-recordings/`; script tạo 20 buổi rồi gửi 20 sự kiện kết thúc ghi hình giả lập qua EventBridge `PutEvents` (nguồn `syncstream.test`, rule chỉ bật ở môi trường test) trong 5 phút. 20 buổi E1 ghi thẳng vào RDS với kênh giả, không gọi IVS CreateChannel (giới hạn 5 lần/giây, không tăng được). Lặp 2 lần. Bổ sung một lượt 3 buổi phát thật (NFR-05) | (a) Làm hỏng có chủ đích từng bước: ffmpeg nhận file sai, Transcribe nhận âm thanh hỏng, API key LLM sai; sửa rồi Redrive. (b) Gửi trùng sự kiện kết thúc ghi hình. (c) Tắt rule EventBridge rồi phát một buổi. (d) Kill task API trong lúc k6 chạy | (a) Mở link trực tiếp bằng tài khoản ngoài lớp, không đăng nhập và token hết hạn. (b) Mở URL xem lại không có hoặc sai signed cookie, và cookie của buổi khác. (c) Dùng credentials của từng role gọi thao tác ngoài quyền. (d) Kết nối RDS từ internet |
| Metric | Số Fargate task chạy đồng thời theo thời gian; thời gian từng bước; tổng thời gian p50/p95; tỉ lệ lỗi; số lần retry và throttle; chi phí ước tính của lượt chạy | Thời gian phát hiện; trạng thái execution và `failed_step`; thời gian từ Redrive tới READY; số execution, đoạn bản ghi lời và chương sau khi chạy (không trùng); bản ghi gốc còn nguyên | Mã phản hồi hoặc lỗi của từng thao tác |
| Kết quả mong đợi | 20/20 READY; số task tăng theo số việc rồi về 0; không buổi nào FAILED vì throttle; p95 ghi lại so với mục tiêu NFR-04 | Lỗi có log và cảnh báo; execution FAILED tại đúng bước; Redrive chạy tiếp từ bước đó và tới READY; sự kiện trùng không tạo execution thứ hai; reconciler khởi động buổi bị thiếu sự kiện trong ≤ 20 phút; API phục hồi khi task chết | Không xem được; 403 từ CloudFront; AccessDenied; kết nối thất bại |
| Bằng chứng | Biểu đồ dashboard; truy vấn Logs Insights trên log ECS Task State Change; bảng thời gian xuất từ lịch sử execution; Cost Explorer | Ảnh console execution trước và sau Redrive; log; email cảnh báo; truy vấn đếm bản ghi trong RDS; danh sách object S3 trước và sau | Ảnh màn hình và log lệnh; mã lỗi |
| Yêu cầu | NFR-04, NFR-05, NFR-06, NFR-15, NFR-16 | FR-14, NFR-07, NFR-08, NFR-09, NFR-10, NFR-15 | FR-02, FR-06, FR-09, NFR-12, NFR-13, NFR-14 |

### 8.2 Kịch bản demo chức năng

| # | Kịch bản | Thao tác | Kết quả mong đợi | Yêu cầu |
| --- | --- | --- | --- | --- |
| D1 | Một buổi học trọn vẹn | Giáo viên tạo lớp và buổi học, phát 10 phút bằng OBS; 3 học sinh ghi danh, xem và chat; giáo viên xóa một tin; dừng phát rồi mở trang xem lại | Xem trực tiếp với độ trễ thấp; video xem lại phát được trong mục tiêu NFR-02; trạng thái tự đổi tới READY; có bản ghi lời, tóm tắt và chương; bấm chương thì nhảy đúng chỗ | FR-01 đến FR-12, FR-14, NFR-01, NFR-02, NFR-03, NFR-11 |
| D2 | Tìm kiếm | Tìm 10 từ khóa trên 5 buổi mẫu | Kết quả trỏ đúng buổi và mốc thời gian; bấm vào mở đúng chỗ | FR-13 |
| D3 | Ask the Lecture (nếu có) | Hỏi 20 câu có đáp án và 5 câu không có trong bài | Câu trả lời có dẫn nguồn bấm được; câu không có trong bài trả lời không tìm thấy | FR-15, NFR-18 |
| D4 | Vận hành và triển khai | Apply rồi destroy môi trường disposable; merge thử một PR | Môi trường dựng trong mục tiêu và xóa sạch; tự deploy | NFR-17 |

## 9. Vấn đề cần kiểm chứng trên AWS

Ngày 2/11 đã xác nhận: tài khoản dùng được IVS và Transcribe ở `us-east-1`; Bedrock bị quota 0 nên đổi sang API LLM bên ngoài. Các điểm dưới đây chưa kiểm chứng; mỗi điểm có cách thử và phương án nếu sai. Mục 1–8 thử xong trong 2–3/11, các mục còn lại thử khi làm tới phần liên quan, trước 8/11.

| # | Cần xác nhận | Cách thử | Nếu không đúng |
| --- | --- | --- | --- |
| 1 | Kênh IVS ở chế độ cần xác thực chặn được người không có token hợp lệ | Import cặp khóa phát lại, ký thử token, mở link có token, không token và token hết hạn | Không dùng giải pháp giấu URL. Báo cáo ghi FR-06 chưa đạt và tìm lỗi cấu hình; đây là yêu cầu bắt buộc |
| 2 | IVS ghi hình ra S3 đúng cấu trúc ở mục 6.4, có `recording-ended.json`, và phát đủ các sự kiện ở mục 6.2 qua EventBridge; biết sự kiện đến sau bao lâu so với lúc dừng phát | Kênh thử có cấu hình ghi hình, phát 5 phút, ghi lại sự kiện bằng rule đẩy vào CloudWatch Logs | Sửa ánh xạ sự kiện; nếu thiếu sự kiện kết thúc thì reconciler dựa vào `recording-ended.json` |
| 3 | Cửa sổ kết nối lại phù hợp: đủ ngắn cho NFR-02, đủ dài để mạng chập chờn không tạo bản ghi thứ hai | Thử 30 và 60 giây, ngắt OBS 20 giây rồi phát lại | Chọn giá trị cân bằng và ghi lại; nới NFR-02 nếu cần |
| 4 | Transcribe `vi-VN` đủ dùng và đủ nhanh cho bài giảng 60 phút; quota job đồng thời đủ cho 20 job | Chạy 1 file 10 phút và 1 file 60 phút; xem Service Quotas | Hạ chỉ tiêu NFR-03 và NFR-18; nếu quota thấp thì retry khi bị giới hạn và ghi rõ trong E1 |
| 5 | API LLM bên ngoài trả JSON tiếng Việt đúng mục 6.5 cho bản ghi lời 60 phút; biết giới hạn request và token mỗi phút của gói | Gọi thử từ Lambda với bản ghi lời của mục 4 | Đổi model hoặc nhà cung cấp bằng cấu hình; chia bản ghi lời dài thành phần rồi tóm tắt từng phần |
| 6 | Quota Fargate On-Demand vCPU của tài khoản đủ cho E1 (20 task × 1 vCPU, cộng API) | Xem Service Quotas, chạy thử 10 task cùng lúc | Xin tăng quota; trong lúc chờ, retry khi bị từ chối và báo cáo số task đồng thời tối đa thực tế |
| 7 | **Spike:** ffmpeg thoát mã khác 0 thì `EXTRACT_AUDIO` lỗi và không sang `TRANSCRIBE`; retry và Redrive chạy lại chính ffmpeg, không chỉ chạy lại bước kiểm tra | Dựng child state machine `extract-audio` (`runTask.sync` rồi Choice đọc `ExitCode`) gọi từ state machine cha qua `startExecution.sync:2`. Cho container `exit 1`: xác nhận execution cha dừng tại `EXTRACT_AUDIO`, không chạy `TRANSCRIBE`; đếm số task ECS được chạy qua các lần retry; sửa lệnh thành thành công rồi Redrive execution cha và xác nhận có child mới và task ECS mới | Nếu Redrive không tạo child mới: đưa retry vào trong child bằng vòng lặp RunTask có đếm lượt, và chạy lại bằng một execution mới của riêng `extract-audio`; ghi rõ trong báo cáo. Không đặt bước kiểm tra mã thoát riêng trong state machine cha |
| 8 | Chi phí nằm trong ngân sách theo bảng giá thực tế | Tra lại đơn giá chưa xác minh ở mục 9 của tài liệu kiến trúc; đặt Budget alert | Giảm số lượt E1, dùng bản ghi 5 phút, tắt API và RDS khi không làm |
| 9 | Redrive chạy tiếp đúng bước lỗi với vòng chờ Transcribe; sự kiện trạng thái execution có phát lại khi Redrive | Execution thử có bước Lambda cố tình lỗi, Redrive sau khi sửa | Nếu không phát sự kiện khi Redrive thì reconciler đồng bộ trạng thái từ `DescribeExecution` |
| 10 | Full-text PostgreSQL với cấu hình `simple` và `unaccent` tìm được tiếng Việt có dấu và không dấu | Nạp bản ghi lời mẫu, thử 20 truy vấn | Chuẩn hóa văn bản trước khi lưu và trước khi tìm; ghi hạn chế trong báo cáo |
| 11 | Signed cookie của CloudFront áp dụng được cho cả thư mục HLS của một kênh, và cookie của buổi này không mở được buổi khác | Ký cookie cho một thư mục, mở playlist và đoạn video của hai buổi | Sửa policy của cookie; không chuyển sang URL công khai |
| 12 | IVS Web Broadcast SDK phát được từ trình duyệt (chỉ khi làm FR-16) | Trang thử với camera và chia sẻ màn hình | Chỉ hỗ trợ OBS |
| 13 | Bucket policy bảo vệ `ivs/*` không chặn chính IVS, vốn ghi bằng service-linked role `AWSServiceRoleForIVSRecordToS3` | Ghi hình thử thành công khi chưa có lệnh Deny; lấy ARN chính xác của role trong IAM; thêm Deny loại trừ đúng ARN đó bằng `aws:PrincipalArn`; ghi hình thử lại và thử xóa bằng role khác | Gỡ lệnh Deny, giữ bảo vệ bằng IAM của từng role; ghi rõ trong báo cáo |

## 10. CHANGELOG v1.0 → v1.1

Bảng này áp dụng cho cả SRS và tài liệu kiến trúc.

| # | Thay đổi | Lý do | Tác động |
| --- | --- | --- | --- |
| 1 | Một kênh IVS mỗi buổi học thay cho một kênh mỗi lớp | Ánh xạ trực tiếp kênh, sự kiện, bản ghi và quyền xem với `session_id`; signed cookie giới hạn theo thư mục của kênh | Backend tạo và xóa kênh theo buổi; sự kiện tìm buổi theo ARN kênh; FR-04, mục 6.2, 6.4 |
| 2 | Pipeline: EventBridge → Lambda dispatcher → Step Functions Standard; `EXTRACT_AUDIO` dùng `ecs:runTask.sync` | Bỏ phần tự xây: SQS `session-ended`, SQS `audio-jobs`, worker service tự poll, task token, heartbeat, scaling theo độ dài hàng đợi | Ít thành phần hơn; co giãn là một task cho mỗi việc, không phải ECS Service Auto Scaling; NFR-06 viết lại |
| 3 | Retry và chạy lại bằng Step Functions Redrive; bỏ `start_step`, `processing_run`, thư mục `run-{n}` | Dùng năng lực có sẵn; execution FAILED giữ nguyên để Redrive, không Catch rồi kết thúc thành công | Mỗi bước phải idempotent; `failed_step` lấy từ lịch sử execution; không còn API reprocess |
| 4 | Thêm reconciler chạy định kỳ | Sự kiện IVS có thể đến muộn, trùng, sai thứ tự hoặc không đến | NFR-10 mới; thử nghiệm E2(c) |
| 5 | Trạng thái tách thành `session_status`, `recording_status`, `processing_status`; thêm `RECORDING_FAILED` | Phân biệt lỗi ghi hình với lỗi xử lý; không khẳng định khôi phục được video chưa ghi | Mục 6.1, 5.5; giao diện hiển thị theo ba cột |
| 6 | Polling trạng thái mỗi 3 giây thay cho WebSocket và `LISTEN/NOTIFY` | Lưu lượng nhỏ, bớt kết nối dài và một luồng dữ liệu | NFR-11 thành p95 ≤ 5 giây; bỏ `/ws` và mục sự kiện realtime |
| 7 | Bỏ khỏi phạm vi: tóm tắt cuốn chiếu, gom câu hỏi bằng AI, đánh dấu câu hỏi, câu hỏi ôn tập, giáo viên sửa nội dung, phát lại chat, thống kê và chi phí theo buổi, tìm theo vector | Tập trung vào MVP và phần chứng minh cloud | FR đánh số lại liên tục: 16 FR gồm 14 Must, 1 Should, 1 Could; bỏ EventBridge Scheduler cho tóm tắt cuốn chiếu |
| 8 | Thêm Ask the Lecture (Should) bằng truy xuất full-text, không vector | Tăng tính tương tác với chi phí thấp, tái dùng dữ liệu bản ghi lời | FR-15, mục 5.4, 6.5; NFR-18 thêm tiêu chí trả lời có dẫn nguồn |
| 9 | Phát từ trình duyệt chuyển xuống Could; OBS là cách phát bắt buộc | Giảm rủi ro cho Frontend | FR-05, FR-16 |
| 10 | Bỏ RDS Multi-AZ, hai NAT instance và NFR mất một AZ; giữ một NAT instance | Không trực tiếp phục vụ demo, tốn chi phí và công | Thử nghiệm phục hồi tập trung vào pipeline (E2); NAT là điểm lỗi đơn đã biết, có tự phục hồi bằng EC2 auto recovery |
| 11 | Lambda gọi LLM và Lambda Transcribe đặt ngoài VPC | Không cần tài nguyên private, không phụ thuộc NAT | Chỉ các Lambda cần RDS mới ở trong VPC |
| 12 | Bỏ AWS WAF và customer-managed KMS key; dùng SSE-S3 và key AWS quản lý cho RDS | Không cần cho phạm vi demo, giảm chi phí và cấu hình | Bỏ chỉ tiêu chặn tần suất request; NFR-14 viết lại; vẫn HTTPS, mã hóa lưu trữ, quyền tối thiểu |
| 13 | Xóa phương án dự phòng "kênh công khai nhưng giấu URL" | Giấu URL không phải cơ chế bảo mật | Kênh xác thực bằng token là điều kiện bắt buộc (mục 9, điểm 1) |
| 14 | Kiểm thử tái tạo hạ tầng chỉ trên môi trường disposable | Không destroy môi trường có dữ liệu thật | NFR-17; phân biệt hạ tầng tĩnh (AWS CDK) và tài nguyên động (backend) |
| 15 | NFR-02 đo từ lúc giáo viên dừng phát tới lúc phát được; NFR-04 tách thành E1 (bản ghi có sẵn) và NFR-05 (phát thật); mọi chỉ tiêu ghi là mục tiêu dự kiến | Đo đúng trải nghiệm người dùng; không khẳng định số chưa đo | Mục 4, 8 |
| 16 | Thêm ba thực nghiệm E1–E3 với metric, kịch bản, kết quả mong đợi và bằng chứng; thêm đánh giá chất lượng bản ghi lời, tóm tắt, chương | Lấy điểm phần giải pháp cloud bằng số liệu | Mục 8; NFR-18 |
| 17 | Chi phí tính lại theo đơn giá từ AWS Pricing API ngày 2/11, tách AWS và LLM; số 97 USD cũ không còn dùng | Số cũ là ước lượng chưa tra cứu | Mục 9 của tài liệu kiến trúc |
| 18 | Chương do LLM chọn theo mã đoạn, mốc thời gian lấy từ dữ liệu bản ghi lời | LLM không thể trả mốc thời gian sai hoặc ngoài thời lượng | Mục 6.5 |
| 19 | EXTRACT\_AUDIO chạy trong child state machine extract-audio (runTask.sync rồi kiểm tra mã thoát của container), gọi từ state machine cha bằng startExecution.sync:2 | runTask.sync có thể coi task đã dừng là xong dù ffmpeg lỗi; nếu bước kiểm tra mã thoát nằm riêng trong state machine cha thì Redrive chỉ chạy lại bước kiểm tra | Lỗi nổi lên ở bước cha; retry và Redrive tạo child mới, chạy lại ffmpeg; mục 9 điểm 7 thành spike; kiến trúc mục 3 |
| 20 | Reconciler quét S3 theo ID kênh cho mọi buổi chưa có bản ghi hoàn tất, kể cả buổi còn SCHEDULED | Tắt mọi rule trước khi phát (E2c) thì buổi kẹt ở SCHEDULED và NONE; bản trước chỉ xét LIVE, ENDED, RECORDED, PROCESSING nên bỏ sót | Mục 6.1 cho phép nhảy qua giá trị giữa; kiến trúc mục 7.2; kênh mồ côi chỉ xóa sau khi đã quét S3 |
| 21 | Bucket policy bảo vệ ivs/\* loại trừ đúng service-linked role AWSServiceRoleForIVSRecordToS3; chỉ bật sau khi ghi hình thử thành công | IVS ghi S3 bằng service-linked role; Deny sai làm IVS không ghi hình được | Mục 9 điểm 13; kiến trúc mục 5.3; thứ tự việc trong sheet |
| 22 | Hạ tầng dùng AWS CDK (Python) thay Terraform; region ap-south-1, tài khoản 505464394550 đứng riêng (4–5/11) | Cả nhóm viết Python; CDK sinh CloudFormation nên deploy, rollback và diff có sẵn. Tài khoản trong Organization mất credit Free Tier | Mục 2.2, NFR-17; tên công việc trong sheet và tài liệu kiến trúc |
| 23 | Log chat IVS Chat ghi vào CloudWatch Logs thay cho S3 chat-logs/ | Ghi S3 khiến IVS Chat tự sửa bucket policy, lần deploy sau CDK ghi đè làm hỏng log; CloudWatch có log sau khoảng 10 giây | Mục 6.4 |
| 24 | Buổi học chỉ kết thúc khi giáo viên bấm (POST /sessions/{id}/end); Stream End chỉ đánh dấu mất tín hiệu; một buổi nhiều mảnh ghi hình (bảng session\_recordings), bỏ extra\_recording\_count (7/11) | Phát thử 7/11: OBS rớt mạng làm buổi tự ENDED, phát lại không vào được buổi | Mục 2.3, 5.1, 5.5, 6.1, 6.2, 6.6; reconciler thêm việc tự kết thúc buổi sau 30 phút không có luồng; pipeline nối các mảnh |
| 25 | Chạy lại bằng execution mới tên ss-{session\_id}-r{n} khi Redrive không dùng được | Redrive chỉ trong 14 ngày và dùng định nghĩa state machine cũ; tên execution bị khóa 90 ngày | Mục 6.3 |
| 26 | Signed cookie đặt Path theo thư mục kênh; E1 không tạo kênh IVS thật; OBS bắt buộc 720p30, CBR khoảng 2.500 kbps | Mở nhiều tab không đè cookie; CreateChannel giới hạn 5 lần/giây, không tăng được; kênh BASIC ngắt luồng trên 3,5 Mbps | Mục 5.3, 5.5, 8.1 |
| 27 | FR-13: full-text lọc ứng viên, LLM chọn tối đa 5 khoảng thời gian và giải thích; đoạn trích tô đúng từ có dấu (cấu hình full-text `vi_unaccent`, migration 0004) (13/11) | Kết quả full-text chỉ cho biết chỗ có chữ, không cho biết bài giảng nói gì; ts_rank xếp đoạn có từ rải rác trên đoạn có nguyên cụm | Mục 3, 5.3, 6.5, 6.6; task API được gọi Bedrock |
| 28 | FR-15 làm thật: trợ giảng ở cột phải trang xem lại, gửi kèm vị trí đang xem, 4 lượt hỏi đáp trước và khung hình video; API gọi Bedrock trực tiếp, không qua Lambda `ask` (13/11) | Học sinh hỏi "đoạn này", "công thức trên bảng" là hỏi về chỗ đang xem; bản ghi lời không có nội dung viết trên bảng | Mục 3, 5.4, 6.5; kiến trúc mục 2, 5.1, 5.3 |
| 29 | LLM đổi sang Claude Haiku 4.5 trên Bedrock (inference profile global); Nova 2 Lite dự phòng (13/11) | Bedrock được gỡ quota 13/11; Haiku tốt hơn cho tiếng Việt và đọc được ảnh | Mục 6.5; kiến trúc quyết định 5 |
| 30 | Thêm FR-17 Modules kiểu Canvas: mục, nội dung, bài tập, nộp, chấm; bucket tài liệu riêng; migration 0005 (bảng `modules`, `module_items`, `submissions`) (13/11) | Lớp cần nơi để tài liệu, đường dẫn và bài tập cạnh buổi học | Mục 3, 5.6, 6.4, 6.6; kiến trúc mục 5.3, 5.4 |
| 31 | Reconciler dọn kênh IVS và phòng chat của buổi RECORDED một lần (cột `ivs_cleaned_at`, migration 0003); `end_session` không xóa kênh; trang buổi đã kết thúc không có chat (13/11) | Xóa kênh ngay khi kết thúc làm mất mảnh ghi hình đến muộn; kênh cũ tồn lại tốn quota | Kiến trúc mục 5.5, 7.2 |
