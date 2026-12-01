# Khung báo cáo môn Điện toán đám mây cho SyncStream

**Tên đề tài đề xuất:** SyncStream – Nền tảng livestream lớp học và hậu kỳ bài giảng tự động trên AWS.

Báo cáo đi theo vòng đời một buổi học, từ giảng viên phát trực tiếp và sinh viên xem, qua giai đoạn ghi hình và xử lý tự động, đến lúc có tài liệu xem lại. Câu hỏi xuyên suốt là hệ thống chịu tải cuối tiết, phục hồi khi lỗi hoặc thiếu sự kiện, và bảo vệ quyền xem như thế nào. [SRS mục 1, 4 và 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

Chương 4–5 lấy cấu hình hiện thực từ CDK, ASL và mã nguồn tại commit `1a305f2`. Chương 6 dùng SRS làm tiêu chí nghiệm thu và ghi riêng kết quả từng lượt đo. Các sai khác và nguồn kiểm tra đã được ghi trong [bảng đối chiếu SRS và kiến trúc](doi-chieu-srs-kien-truc.md).

## Phân bổ 46 trang

Mốc 40–50 trang áp dụng cho **toàn bộ PDF A4**, tính cả bìa, phần đầu, tài liệu tham khảo và phụ lục. Mốc 46 trang gồm 5 trang đầu, 36 trang nội dung chính, 2 trang tài liệu tham khảo và 3 trang phụ lục. Cột trang dưới đây dùng để duyệt dung lượng. Số trang thực sẽ chốt sau khi đặt hình và biên dịch. [Template XeLaTeX](report/latex/README.md)

| Phần | Nội dung | Trang dự kiến | Số trang |
| --- | --- | ---: | ---: |
| Đầu báo cáo | Bìa, mục lục, tóm tắt, phân công, danh mục hình/bảng hoặc viết tắt | 1–5 | 5 |
| Chương 1 | Tổng quan đề tài và yêu cầu | 6–8 | 3 |
| Chương 2 | Cơ sở kỹ thuật của SyncStream | 9–11 | 3 |
| Chương 3 | Dịch vụ AWS và quyết định lựa chọn | 12–15 | 4 |
| Chương 4 | Thiết kế và kiến trúc hệ thống | 16–23 | 8 |
| Chương 5 | Hiện thực, triển khai và vận hành | 24–28 | 5 |
| Chương 6 | Thực nghiệm, năng lực đáp ứng và chi phí | 29–39 | 11 |
| Chương 7 | Kết luận và hướng phát triển | 40–41 | 2 |
| Tài liệu tham khảo | Nguồn kỹ thuật, nghiên cứu, đơn giá và số liệu | 42–43 | 2 |
| Phụ lục | Ma trận, bằng chứng thực nghiệm và liên kết cần tra cứu | 44–46 | 3 |

Phần đầu dùng khoảng một trang mỗi phần cho bìa, mục lục, tóm tắt, phân công và danh mục. Nếu mục lục dài hai trang, có thể gộp phần phân công với tóm tắt như bố cục của bản preview. Bốn trang dự phòng từ mốc 46 tới 50 ưu tiên cho sơ đồ kiến trúc, kết quả kiểm thử và bảng nghiệm thu nếu bảng kéo dài.

## Chương 1. Tổng quan đề tài và yêu cầu (3 trang)

1. **1.1 Bối cảnh và bài toán.** Nêu vấn đề lớp trực tuyến, bản ghi dài khó tra cứu và tải hậu kỳ dồn sau giờ học.
2. **1.2 Mục tiêu và phạm vi.** Mô tả giảng viên, sinh viên và người vận hành. Tóm tắt live/chat, lưu bản ghi, xem lại theo mốc, tìm kiếm và hỏi đáp. Trình bày học phần và bài tập ở mức tổng quan sản phẩm.
3. **1.3 Yêu cầu và tiêu chí nghiệm thu.** Nhóm FR theo hành trình người dùng và ưu tiên của SRS. Bảng NFR chính gồm độ trễ live/replay, tải API, co giãn hậu kỳ, phục hồi, bảo mật và ngân sách. Gắn mỗi nhóm với một phép đo ở Chương 6.
4. **1.4 Đóng góp của nhóm.** Mô tả cơ chế chạy theo sự kiện, khởi chạy FFmpeg theo từng bản ghi, đối soát khi lỡ sự kiện và cách nhóm kiểm chứng bằng E1–E3.

**Tư liệu:** [SRS mục 1–4, 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Tổng quan phần đã làm](tong-quan-da-lam.md)

## Chương 2. Cơ sở kỹ thuật của SyncStream (3 trang)

1. **2.1 Live streaming và video xem lại.** Khái niệm ingest, HLS, master/media playlist, CDN và adaptive bitrate (ABR). Dùng một hình nhỏ mô tả playlist và các đoạn video.
2. **2.2 Xử lý theo sự kiện trên cloud.** Event-driven, task chạy theo việc, retry, idempotency và đối soát. Giải thích ở mức đủ để đọc state machine ở Chương 4.
3. **2.3 Từ bản ghi đến tài liệu tra cứu.** Liên hệ quyền xem theo lớp, trạng thái ghi hình, xử lý âm thanh và tìm kiếm theo mốc bài giảng.
4. **2.4 Ba dạng tải trong một buổi học.** Mô tả tải API, media và hậu kỳ để nối các quyết định ở Chương 3 với các phép đo ở Chương 6.

**Tư liệu:** [SRS mục 1, 5](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Kiến trúc mục 1–3](<SyncStream — Kiến trúc cloud trên AWS.md>)

## Chương 3. Dịch vụ AWS và quyết định lựa chọn (4 trang)

1. **3.1 Phát và phân phối nội dung.** IVS Low-Latency, IVS Chat, S3 và CloudFront. Giải thích vai trò của IVS, cách ghi HLS và vì sao quyền xem lại cấp theo thư mục bằng signed cookie.
2. **3.2 Mạng, tính toán và dữ liệu.** VPC, NAT instance trên EC2, ALB nội bộ, ECS Fargate, ECR, RDS PostgreSQL và S3 Gateway Endpoint. So sánh NAT instance với NAT Gateway theo chi phí nền và trách nhiệm vận hành. Nêu lý do dùng PostgreSQL cho dữ liệu quan hệ và full-text.
3. **3.3 Điều phối và xử lý bài giảng.** EventBridge, Lambda, Step Functions Standard, Fargate/FFmpeg, Transcribe và Bedrock. Giải thích phạm vi FFmpeg trong SyncStream là tách và nối âm thanh. Nêu lý do dùng Transcribe batch và workflow có Redrive.
4. **3.4 Xác thực, giám sát và hạ tầng dưới dạng mã.** Cognito, IAM, Secrets Manager, SQS DLQ, CloudWatch, SNS và CDK/CloudFormation. Mỗi nhóm dịch vụ viết theo ba ý là vai trò, lý do chọn và đánh đổi.

**Bảng chính:** Bài toán → dịch vụ chọn → phương án cân nhắc → lý do và đánh đổi. Ưu tiên ba quyết định cần bảo vệ khi trình bày là IVS thay cho tự vận hành hạ tầng phát, Fargate chạy FFmpeg theo việc kết hợp Step Functions, và NAT instance với RDS Single-AZ để kiểm soát chi phí nền. [Kiến trúc mục 4–6, 8](<SyncStream — Kiến trúc cloud trên AWS.md>) · [CDK entry point](../infra/app.py) · [Báo cáo AWS Chương 3](bao-cao-aws.md#chương-3-dịch-vụ-aws-và-quyết-định-lựa-chọn)

## Chương 4. Thiết kế và kiến trúc hệ thống (8 trang)

1. **4.1 Sơ đồ tổng thể (1 trang).** Vẽ ba luồng live/chat, hậu kỳ và xem lại theo mã hiện hành. Ghi IVS `ADVANCED_HD` cho kênh mới, API 1–6 task theo CPU và request, Ask the Lecture gọi Bedrock từ API. Vẽ riêng đường video tới trình duyệt và đường API qua CloudFront, ALB nội bộ, ECS, RDS.
2. **4.2 Kiến trúc mạng và quyền truy cập (1,5 trang).** VPC `10.20.0.0/16` hai AZ, subnet public/private/isolated, NAT, S3 endpoint và `AppSg` chung. Nêu đường CloudFront → ALB dùng HTTP trong VPC origin, cùng phạm vi OAC và IAM thực tế trong CDK.
3. **4.3 Luồng buổi học trực tiếp và ghi hình (1 trang).** Tạo lớp/buổi, cấp token sau khi kiểm ghi danh, phát qua OBS hoặc trình duyệt, chat, ghi từng mảnh và chốt khi kết thúc. Đưa bảng ba trục trạng thái `session_status`, `recording_status`, `processing_status`.
4. **4.4 Pipeline và xử lý lỗi (2,5 trang).** Sơ đồ Step Functions cha–con với `EXTRACT_AUDIO → TRANSCRIBE → SUMMARIZE → PUBLISH`, ghi input `recording_prefixes`. Giải thích kiểm mã thoát, tên execution, status-sync và reconciler. Bảng sự cố chỉ ra điều kiện tự chốt buổi, DLQ của target EventBridge và các ca phục hồi đã thử.
5. **4.5 Xem lại, tìm kiếm và trợ giảng (1 trang).** Signed cookie theo kênh, nối nhiều mảnh, đồng bộ transcript và chương với thời điểm phát. Mô tả full-text PostgreSQL kết hợp Bedrock và trích dẫn theo mã đoạn. Nêu giới hạn ABR của playlist nối.
6. **4.6 Thiết kế dữ liệu (1 trang).** ERD rút gọn cho lớp, ghi danh, buổi, mảnh ghi hình, đoạn bản ghi lời và chương. Sơ đồ S3 tách bản ghi IVS gốc, dữ liệu `derived/` và bucket tài liệu. Dẫn đến spec OpenAPI đầy đủ trong repo.

**Hình chính:** Sơ đồ AWS tổng thể, chi tiết VPC, state machine cha–con và ERD rút gọn. [Bản vẽ ngày 18/11](../output/pdf/syncstream-kien-truc-cloud.drawio) còn ghi `BASIC`, 1–3 task và chưa nối HLS nhiều mảnh. Cập nhật các nhãn theo [bảng đối chiếu](doi-chieu-srs-kien-truc.md) khi làm hình nộp. [SRS mục 5–6](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Báo cáo AWS Chương 4](bao-cao-aws.md#chương-4-thiết-kế-và-kiến-trúc-hệ-thống)

## Chương 5. Hiện thực, triển khai và vận hành (5 trang)

1. **5.1 Cấu trúc repo và thành phần ứng dụng.** Chỉ đường dẫn chính cho frontend, FastAPI, pipeline, ASL, CDK, migration và các script thử nghiệm.
2. **5.2 Hạ tầng triển khai bằng CDK.** Bảng 5 stack Network, Data, Auth, App và Pipeline nêu tài nguyên chính, phụ thuộc và các cấu hình quan trọng. Mô tả luồng kiểm tra cục bộ, synth, xem diff, phê duyệt và deploy theo quy trình repo.
3. **5.3 Tích hợp và triển khai liên tục.** GitHub Actions chạy CI; push `main` chạy diff; thao tác thủ công mới deploy App/Pipeline với OIDC. Nêu mốc kiểm chứng hạ tầng và điều kiện tái tạo môi trường ở NFR-17.
4. **5.4 Quan sát và vận hành.** Chỉ ra dashboard, log, alarm, SNS, trạng thái execution và thao tác giảm chi phí sau buổi thử. Bằng chứng số task và thời gian từng bước lấy từ log ECS và lịch sử Step Functions. Ghi rõ phần cảnh báo ghi hình còn cần xác minh vì bộ lọc và log dispatcher đang dùng trường khác nhau.
5. **5.5 Kịch bản demo D1.** Phát một buổi, sinh viên xem và chat, kết thúc, có replay, nhận `READY`, mở chương hoặc đoạn transcript để tua. Đặt liên kết video demo cùng mốc xem D1, E1 và E2 nếu đã quay.

**Tư liệu:** [CDK và cách triển khai](../infra/README.md) · [CI](../.github/workflows/ci.yml) · [Deploy](../.github/workflows/deploy.yml) · [SRS mục 8.2](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>)

## Chương 6. Thực nghiệm, năng lực đáp ứng và chi phí (11 trang)

Mỗi thí nghiệm có mục tiêu và NFR, cấu hình và đầu vào, cách lấy mốc, số đo, cách diễn giải và nhận xét về giới hạn. Bản thảo hiện dùng log E1–E3/k6 ngày 19–20/11 và biên bản S3.08 ngày 28/11/2026. Đặt p50/p95, tỉ lệ lỗi và số task cùng bảng khi chúng cùng thuộc một lượt. [Nguồn số đo](bao-cao-aws.md#61-phương-pháp-đo)

| Mục | Số trang | Nội dung cần viết | Bằng chứng chính |
| --- | ---: | --- | --- |
| **6.1 Phương pháp đo** | 0,5 | Phiên bản, ngày chạy, stage, nguồn tạo tải, dữ liệu đầu vào. Định nghĩa VU, RPS, p50/p95 và các mốc tính thời gian. | [Hướng dẫn thực nghiệm](../scripts/THUC-NGHIEM.md) |
| **6.2 E1 – Tải hậu kỳ** | 2 | Hai lượt rải và một lượt dồn, ghi thời lượng cửa sổ thực. Lượt dồn 20/20 execution thành công, p95 181,2 s, task FFmpeg 0 → 20 → 0. | Biểu đồ số task theo thời gian và bảng p50/p95, retry, throttle. [Báo cáo AWS mục 6.2](bao-cao-aws.md#62-e1--tải-hậu-kỳ-cuối-tiết) |
| **6.3 E2 – Phục hồi** | 1,5 | HLS hỏng và Redrive, âm thanh im lặng, sự kiện trùng, thiếu sự kiện IVS và dừng task API. Với ca thiếu sự kiện, ghi 138 s tính từ lúc kết thúc qua API. | Timeline `FAILED → READY`, trạng thái trước/sau và số bản ghi để đối chiếu. [Báo cáo AWS mục 6.3](bao-cao-aws.md#63-e2--phục-hồi-và-tính-lặp-an-toàn) |
| **6.4 E3 – Bảo mật** | 1 | Quyền xem live/replay, IAM, mạng RDS và mã hóa. Ghi rõ từng phép thử là lời gọi thật hay mô phỏng. | Bảng quyền và mã phản hồi. Ma trận mô phỏng mới nhất khớp 44/45. [Báo cáo AWS mục 6.4](bao-cao-aws.md#64-e3--quyền-truy-cập-và-mạng) |
| **6.5 API và giờ cao điểm** | 2 | Lượt 200 VU trong 5 phút có p95 584 ms, vượt ngưỡng 500 ms. Lượt 20 luồng + 400 VU chiều 20/11 có p95 918 ms, 2/67.888 request lỗi và 20/20 buổi `READY`. Tải 800 người xem thuộc kịch bản dự báo. | Bảng VU, request/s, p95, lỗi, số task và ghi chú mạng ingest. [Báo cáo AWS mục 6.5](bao-cao-aws.md#65-hiệu-năng-api-và-giờ-cao-điểm-phát-thật) |
| **6.6 Chất lượng video và nội dung AI** | 1 | S3.08 ngày 28/11 có 5 mức live/replay một mảnh, trung vị đoạn lên CDN 1,2 s trên 24 mẫu, buổi thử tới `READY` sau 252 s. Nêu phạm vi đo live đầu cuối và tình trạng bảng chấm NFR-18. | Bảng rendition, mốc đo CDN và hồ sơ chấm. [Số liệu S3.08](luu-luong-va-chi-phi.md) · [Báo cáo AWS mục 6.6](bao-cao-aws.md#66-chất-lượng-thích-ứng-và-các-chỉ-tiêu-còn-mở) |
| **6.7 Dự báo tải và chi phí** | 2 | Giả định 20 lớp × 40 sinh viên, quy đổi tải polling, giờ lớp/tháng và chi phí theo giờ. Đưa hai bảng cho dự toán vận hành và chi phí đồ án đã ghi nhận. | Bảng giả định, công thức, cấu hình kênh BASIC/ADVANCED_HD và ngày chốt số sử dụng. [Tải và chi phí mục 1–6](luu-luong-va-chi-phi.md) |
| **6.8 Đối chiếu nghiệm thu** | 1 | Bảng yêu cầu → mục tiêu → hiện thực → kết quả đo → trạng thái. Giữ nguyên ngưỡng SRS. Ghi rõ lệch cấu hình, lệch kịch bản hoặc mốc đo, chưa đạt và chưa đo. | [SRS mục 4, 8](<SyncStream — Đặc tả yêu cầu phần mềm (SRS).md>) · [Bảng đối chiếu](doi-chieu-srs-kien-truc.md) |

## Chương 7. Kết luận và hướng phát triển (2 trang)

1. **7.1 Kết quả đạt được.** Tóm tắt sản phẩm đã hiện thực, pipeline co giãn theo việc, khả năng Redrive và đối soát, quyền truy cập video đã thử.
2. **7.2 Hạn chế theo bằng chứng.** Nêu ngưỡng p95 API chưa đạt ở lượt đúng 5 phút, phạm vi tải đã thử, độ trễ live đầu cuối còn thiếu, điểm lỗi đơn và những phần của NFR-18/NFR-17 chưa có số chốt.
3. **7.3 Hướng phát triển.** Gắn mỗi hướng với kết quả đã đo, ví dụ cải thiện khả năng đáp ứng khi lớp vào đồng thời, đánh giá tải 800 người xem và bổ sung phép đo chất lượng bài giảng.

## Tài liệu tham khảo và phụ lục (5 trang)

- **Tài liệu tham khảo (2 trang).** Tài liệu kỹ thuật gốc về IVS, HLS, Step Functions, CloudFront và các nguồn được dùng ở Chương 2–3. Ghi ngày và vùng cho nguồn đơn giá.
- **Phụ lục A (1 trang).** Chỉ mục ma trận FR/NFR, OpenAPI và hợp đồng dữ liệu theo đường dẫn trong repo.
- **Phụ lục B (1 trang).** Chỉ mục kết quả E1–E3, k6, timeline và log rút gọn đã bỏ định danh phiên thử.
- **Phụ lục C (1 trang).** Chỉ mục tài liệu dựng/demo, bảng chấm NFR-18, bảng tính chi phí, repo và video. Nếu còn thiếu bằng chứng, ghi rõ trạng thái ngay tại mục tương ứng.

Chương 3–6 có thể lấy nội dung trực tiếp từ [bản thảo báo cáo AWS](bao-cao-aws.md). Chương 1–2 bổ sung bối cảnh, khảo sát và tiêu chí nghiệm thu để người đọc hiểu các quyết định ở những chương sau.
