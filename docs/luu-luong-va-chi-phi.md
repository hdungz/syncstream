# SyncStream: dự đoán lưu lượng, năng lực đáp ứng và chi phí

Tài liệu cho phần "dự đoán lưu lượng, chứng minh đáp ứng được, ước tính chi phí" của báo cáo. Số đo lấy từ các lượt
chạy trên AWS ngày 19–20/11/2026 (`scripts/THUC-NGHIEM.md`); đơn giá ap-south-1 lấy từ AWS Pricing API (S0.09 ngày
04/11, IVS và EC2 tra lại ngày 20/11). Ô ghi "chờ số đo" sẽ điền sau lượt đo tương ứng.

## 1. Giả định của khách hàng

Khách hàng là một trường (hoặc một khoa) dạy trực tuyến có ghi hình. Bên tư vấn đề xuất các giả định dưới đây, khách
hàng xác nhận hoặc sửa trước khi chốt kế hoạch.

| Thông số | Giá trị | Ghi chú |
|---|---|---|
| Số lớp học trực tuyến cùng giờ (giờ cao điểm) | 20 lớp | Một ca học, các lớp kết thúc gần như cùng lúc |
| Học sinh mỗi lớp | 40 | 20 × 40 = **800 người xem cùng lúc** |
| Độ dài buổi học | 45–60 phút | |
| Số ca mỗi ngày, số ngày học mỗi tháng | 3 ca, 22 ngày | 20 × 3 × 22 = **1.320 giờ học mỗi tháng** |
| Chất lượng phát | 720p, 30 fps, khoảng 1,3 Mbps | Kênh IVS BASIC (không chuyển mã), giới hạn nhận 1,5 Mbps |

## 2. Quy ra tải lên từng thành phần

| Thành phần | Tải ở giờ cao điểm | Cách tính |
|---|---|---|
| IVS nhận luồng (ingest) | 20 luồng phát cùng lúc | Hạn mức tài khoản 100 luồng |
| IVS phát tới người xem | 800 người xem | Hạn mức 15.000 người xem cùng lúc; video không đi qua hạ tầng của mình |
| API (ECS sau ALB) | khoảng **270 request/giây** | Web hỏi `/status` mỗi 3 giây trong lúc buổi chưa xong: 800 / 3; cộng token xem và token chat khi vào lớp (không đáng kể) |
| RDS | khoảng 270 truy vấn đọc ngắn mỗi giây | Mỗi `/status` một truy vấn theo khóa chính |
| Pipeline hậu kỳ | 20 bản ghi 45–60 phút đổ vào cùng lúc khi hết ca | 20 task ffmpeg, 20 job Transcribe, 20 lời gọi tóm tắt |

## 3. Đã đo được gì (bằng chứng năng lực)

| Kịch bản | Kết quả đo | So với nhu cầu |
|---|---|---|
| E1 lượt dồn: 20 bản ghi 10 phút đổ vào cùng lúc | 20/20 READY; task ffmpeg 0 → 20 → 0; chờ khởi động task p95 22 s; tổng thời gian p95 181 s; 29 lần Lambda tóm tắt bị giới hạn (reserved concurrency 3), retry xử lý hết, không buổi nào lỗi | Đáp ứng: pipeline tự co giãn theo số bản ghi; thời gian xử lý gần như không phụ thuộc số buổi |
| E1 hai lượt theo kịch bản SRS (20 bản ghi rải trong 5 phút) | 40/40 READY; p95 137 s và 243 s | Mục tiêu NFR-04 p95 ≤ 1.800 s |
| Giờ cao điểm thật (20/11, 01:16–02:23): 20 lớp phát từ internet công cộng qua IVS, 3 bài giảng thật 22–55 phút + 17 lớp 30 phút, kết thúc cùng lúc; 10 phút cuối 300 học sinh ảo vào xem; API còn cấu hình cũ (1 task, chưa sửa pool) | IVS nhận đủ 20 luồng, không rớt luồng nào. API: 34,5% request lỗi, p95 60 s, số task đứng ở 1 (CPU không tăng nên không co giãn); sau khi tải dừng API vẫn kẹt, **20/20 lệnh "kết thúc buổi" của giáo viên bị quá thời gian chờ**. Deploy bản sửa (mục 4) lúc 02:14, kết thúc 20 buổi lúc 02:17 (cách nhau 13 s): **20/20 READY**, từ lúc kết thúc tới READY p50 304 s, p95 336 s, lâu nhất 368 s (bài 55 phút) | Pipeline, IVS, RDS đáp ứng; cấu hình API cũ **không** đáp ứng (`scripts/out/peak20.json`, `peak20-ready.json`, `k6-peak20-summary.json`) |
| k6 200 người dùng ảo, 1 task API (0,25 vCPU) | p95 394 ms, 0 lỗi, khoảng 52 request/giây, CPU 51–61% | 1 task chịu khoảng 50 request/giây |
| k6 400 người dùng ảo, trước khi sửa | 47–51% lỗi: pool kết nối DB và threadpool chờ nhau, CPU chỉ 3–46% nên co giãn theo CPU không kích hoạt | Phát hiện lỗi thiết kế, đã sửa (mục 4) |
| **Giờ cao điểm lần 2, sau khi sửa** (20/11, 15:13–15:49): 20 lớp 30 phút phát từ internet công cộng, kết thúc cùng lúc; 10 phút cuối **400 học sinh ảo**; API có giới hạn pool, tối đa 6 task, cache kênh IVS trong RAM | k6: **0% lỗi** (67.888 request), p95 918 ms; API co giãn 1 → 4 → 6 task. **20/20 giáo viên kết thúc buổi được ngay lần đầu** (chậm nhất 5,7 s, các lớp cách nhau 4 s) **khi đang có tải**. 20/20 READY, từ lúc kết thúc tới READY p50 276 s, p95 300 s, lâu nhất 319 s. Lưu ý: chiều 20/11 tuyến mạng từ máy phát (Việt Nam) sang điểm nhận IVS ở Mumbai chỉ được khoảng 7 Mbps cho 20 luồng (upload ra internet vẫn còn trống 134 Mbps), nên 10/20 luồng báo `STARVING`, 5–10 fps; bản ghi nhỏ hơn thật nên thời gian tới READY có thể thấp hơn | **Đáp ứng** giờ cao điểm 20 lớp × 40 học sinh ở phía API và pipeline (`scripts/out/peak20.json`, `k6-peak20-summary.json`). Đề xuất cho khách hàng: cân nhắc region gần Việt Nam hơn (ap-southeast-1) cho phần nhận luồng |
| k6 400 người dùng ảo, sau khi sửa, tối đa 6 task (20/11, 02:18–02:53) | Lỗi 0,72% (trước khi sửa 47–51%), không còn lỗi pool DB. Co giãn 1 → 3 (phút 6) → 5 → 6 (phút 9,5); sau tải giảm dần 6 → 5 → 4 → 3 trong 20 phút theo dõi. Lúc 1 task: CPU 93–100%, p95 ALB khoảng 2 s; đủ 6 task: CPU khoảng 30%, **p95 ALB khoảng 40 ms**, khoảng 132 request/giây. k6 tính cả lượt: p95 1,88 s (phần lớn từ 6 phút đầu chờ co giãn). 663 lỗi còn lại đều ở `/playback`: IVS `GetChannel` trả `TooManyRequestsException` (CloudTrail, mẫu 50 sự kiện: 21 bị giới hạn) | Đáp ứng khi đã co giãn xong; còn 2 việc ở mục 4 (`scripts/out/k6-400vu-6task-*.json`) |
| Dừng một task API khi đang tải (E2(d)) | Task mới chạy sau khoảng 47 s; trong khoảng đó 12,4% request lỗi | Điểm lỗi đơn khi chỉ chạy 1 task (mục 4) |

## 4. Kết luận năng lực và đề xuất cho khách hàng

- **Pipeline, IVS, RDS đáp ứng giờ cao điểm 20 lớp** với dư địa lớn: pipeline co giãn theo số bản ghi, IVS nằm xa dưới
  hạn mức, RDS dùng dưới 10% CPU khi API đã quá tải.
- **API là điểm nghẽn.** Nhu cầu khoảng 270 request/giây, trong khi 1 task 0,25 vCPU chịu khoảng 50 request/giây, nên cấu
  hình ban đầu (tối đa 3 task, khoảng 150 request/giây) **không đủ cho 800 người xem**; đã nâng tối đa lên 6 task (khoảng 300 request/giây), mỗi task 8 kết nối DB để 6 task không vượt 79 kết nối của RDS. Đề xuất, theo thứ tự rẻ nhất:
  1. Web hỏi `/status` mỗi 10 giây thay vì 3 giây khi buổi đang LIVE (trạng thái chỉ đổi vài lần mỗi buổi): còn
     khoảng 80 request/giây, 2 task là đủ.
  2. Giới hạn co giãn 6 task (đã làm), co giãn theo CPU 60% và theo số request (mục tiêu 2.000 request/phút mỗi task).
  3. Chạy tối thiểu 2 task trong giờ học để bỏ điểm lỗi đơn (thêm khoảng 5 USD/tháng). Có thêm lý do: co giãn từ 1
     task mất 6–9,5 phút, trong lúc đó p95 khoảng 2 s; lên lịch tăng task trước giờ vào lớp (scheduled scaling) thì
     tránh được khoảng chờ này.
  4. Lưu `playback_url` của kênh vào RDS lúc tạo buổi (hoặc cache trong task) thay vì gọi IVS `GetChannel` mỗi lần học
     sinh vào xem: hết lỗi giới hạn tần suất của IVS ở `/playback`. Đã làm bằng cache trong RAM của từng task
     (mỗi task gọi `GetChannel` một lần cho mỗi kênh); lượt giờ cao điểm lần 2 không còn lỗi `/playback`.
- Đã sửa lỗi pool DB và threadpool chờ nhau (giới hạn request đồng thời bằng số kết nối, trả kết nối trước khi gọi
  AWS), và thêm co giãn theo số request vì tải của API nghẽn ở I/O chứ không ở CPU.

## 5. Chi phí

### 5.1 Chi phí theo giờ học (một lớp 60 phút, 40 người xem)

| Khoản | Đơn giá | Một giờ học (USD) |
|---|---|---|
| IVS nhận luồng, kênh BASIC | 0,20 USD/giờ | 0,20 |
| **IVS phát tới người xem, HD 720p** (Việt Nam tính theo vùng SEA) | 0,092 USD/giờ mỗi người xem | **3,68** |
| IVS Chat | 0,00056 USD/tin gửi, 0,000008 USD/lượt nhận | khoảng 0,18 (200 tin, mỗi tin tới 40 người) |
| Transcribe batch | 0,0001 USD/giây | 0,36 |
| Tách âm thanh, Fargate ARM 1 vCPU 2 GB | 0,02383 USD/vCPU-giờ, 0,00261 USD/GB-giờ | khoảng 0,003 (khoảng 6 phút) |
| Tóm tắt và chia chương, Bedrock Claude Haiku 4.5 | 1 USD và 5 USD mỗi triệu token vào/ra (giá niêm yết, chưa tra lại Pricing API) | khoảng 0,03 |
| Trợ giảng AI (40 câu hỏi) | như trên, khoảng 4.000 token mỗi câu | khoảng 0,20 |
| S3 lưu bản ghi (khoảng 0,6 GB) | 0,025 USD/GB-tháng | 0,015 mỗi tháng lưu |
| **Cộng** | | **khoảng 4,65 USD** |

Phát video tới người xem chiếm khoảng **80%**. Nếu phát SD (480p, 0,046 USD/giờ mỗi người xem) thì còn khoảng 2,8 USD
một giờ học.

### 5.2 Hạ tầng cố định (chạy 24/7, cấu hình hiện tại)

| Khoản | USD/tháng |
|---|---|
| ALB (0,0239 USD/giờ + LCU) | khoảng 22 |
| NAT instance t3.small (0,0224 USD/giờ) | khoảng 16 |
| RDS PostgreSQL db.t4g.micro + 20 GB gp3 | khoảng 18 |
| API ECS Fargate, 1 task 0,25 vCPU 0,5 GB | khoảng 5 |
| Địa chỉ IPv4 công khai (NAT, ALB) | khoảng 11 |
| Secrets Manager, CloudWatch, CloudFront, S3 web | khoảng 6 |
| **Cộng** | **khoảng 78** |

### 5.3 Theo kịch bản khách hàng (1.320 giờ học mỗi tháng)

| Kịch bản | USD/tháng |
|---|---|
| Phát HD | 78 + 1.320 × 4,65 ≈ **6.220** |
| Phát SD | 78 + 1.320 × 2,81 ≈ **3.790** |

Chi phí thật của đồ án tới 14/11: 7,14 USD sử dụng, trừ hết vào credit (Cost Explorer). Lượt E1 20 bản ghi 10 phút tốn
khoảng 1,2 USD Transcribe; lượt giờ cao điểm 20 lớp ước khoảng 10 USD.

## 6. Chất lượng thích ứng theo mạng (S3.08, đo ngày 28/11/2026)

Từ 28/11 buổi mới dùng kênh IVS `ADVANCED_HD`, preset tiết kiệm băng thông (`CONSTRAINED_BANDWIDTH_DELIVERY`):
IVS chuyển mã luồng 720p của giáo viên ra nhiều mức, trình phát tự chọn theo mạng của từng học sinh và cho chọn tay.
Buổi tạo trước đó vẫn dùng kênh `BASIC` một mức. Quay về `BASIC` bằng biến môi trường `IVS_CHANNEL_TYPE`, không sửa code.

| Mã | Yêu cầu | Kết quả đo | Đạt |
|---|---|---|---|
| NFR-19 | Mỗi buổi có ít nhất 4 mức để người xem mạng yếu tự hạ chất lượng | Trực tiếp và bản ghi đều có 5 mức: 720p (1,94 Mbps), 480p (0,78), 360p (0,40), 160p (0,22), chỉ âm thanh (0,14). Đọc được đoạn video của cả 5 mức trong bản ghi bằng signed cookie | Có |
| NFR-20 | Học sinh chọn Tự động, 720p, 480p, 360p, 160p, chỉ âm thanh; đổi không tải lại trang; nhớ lựa chọn | Thử bằng trình phát IVS thật (dev:mock, luồng HLS nhiều mức): đổi sang mức thấp nhất thì video đổi kích thước trong khoảng 3 s; tải lại trang vẫn giữ mức đã chọn. 5 test web | Có |
| NFR-21 | Độ trễ trực tiếp vẫn đạt NFR-01; không cộng dồn sau khi giật | Từ lúc IVS ghi một đoạn tới lúc đoạn đó có trên CDN: trung vị 1,2 s, lớn nhất 4,2 s (24 mẫu, mức 720p và 160p như nhau). Trình phát bật `setRebufferToLive`. Chưa đo từ màn hình phát tới màn hình xem (NFR-01 đầy đủ cộng thêm bộ đệm của trình phát) | Một phần |
| NFR-22 | Chi phí minh bạch | Bảng dưới | Có |
| NFR-23 | Pipeline vẫn READY; tách âm thanh không tải video 720p | Buổi 150 s: READY sau 252 s kể từ lúc kết thúc. Task ffmpeg chỉ tải `audio_only/playlist.m3u8` (17 file, âm thanh 148,1 s, 1,16 MB) | Có |

Chi phí một giờ học, 40 học sinh, giá Đông Nam Á (Việt Nam), kênh `ADVANCED_HD` (phí nhận luồng 0,85 USD/giờ thay vì 0,20):

| Học sinh xem ở mức | IVS một giờ học (USD) | So với BASIC (3,88) |
|---|---|---|
| Cả 40 em 720p | 0,85 + 40 × 0,092 = 4,53 | +17% |
| 20 em 720p, 20 em 480p hoặc thấp hơn | 0,85 + 1,84 + 0,92 = 3,61 | -7% |
| 10 em 720p, 30 em 480p hoặc thấp hơn | 0,85 + 0,92 + 1,38 = 3,15 | -19% |

Mức 480p, 360p, 160p đều tính giá SD (0,046 USD mỗi người mỗi giờ); chỉ âm thanh 0,0092. Hòa vốn với kênh `BASIC`
khi khoảng 14/40 học sinh xem dưới 720p; hòa vốn với IVS Real-Time (41 × 0,092 = 3,77 USD) khi khoảng 17/40.
Tỉ lệ học sinh tự hạ mức là giả định, cần đo bằng số liệu xem thật.

Bản ghi tốn thêm S3 vì ghi đủ 5 mức (khoảng 3,5 Mbps thay vì 2,5 Mbps, tức khoảng 1,6 GB thay vì 1,1 GB mỗi giờ học),
thêm khoảng 0,01 USD mỗi tháng lưu. Đổi lại, bản xem lại cũng tự hạ mức cho học sinh mạng yếu.
