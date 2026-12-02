# 7. Làm việc với agent trong repo SyncStream

[Mục lục](../chay-local-windows.md) | [Trước: API](06-api.md) | [Tiếp: Quy trình hằng ngày](08-xu-ly-loi-va-quy-trinh-hang-ngay.md)

## 7.1. Vai trò của chương này

Đây là hướng dẫn đọc và áp dụng quy tắc của repo, không phải một file `AGENTS.md` mới. Nguồn quy định vẫn là [AGENTS.md tại gốc](../../AGENTS.md) và [CONTRIBUTING.md](../../CONTRIBUTING.md).

Chương này giải thích cách giao việc, kiểm tra phạm vi và đánh giá kết quả. Nó không cấp quyền deploy, sửa tài nguyên AWS, đăng nhập thay người dùng, commit hoặc push ngoài yêu cầu cụ thể.

Khi tài liệu hướng dẫn tóm tắt thiếu chi tiết, đọc mục tương ứng trong quy tắc gốc. Nếu thấy quy tắc hoặc thiết kế mâu thuẫn với việc được giao, nêu rõ mâu thuẫn và trao đổi với người phụ trách thay vì tự chọn cách sửa dữ liệu dùng chung.

## 7.2. Đọc gì trước khi làm?

Theo AGENTS.md mục 0:

1. Đọc quy tắc tại gốc repo.
2. Trước khi sửa code, viết hạ tầng hoặc chạy lệnh AWS, đọc tài liệu SRS và kiến trúc theo phạm vi yêu cầu của quy tắc gốc.
3. Với tài liệu dài, đọc mục lục rồi trọn phần liên quan; tối thiểu SRS mục 6 khi đụng API, schema, trạng thái hoặc pipeline.
4. Đọc tổng quan đã làm để tránh thực hiện lại phần đã triển khai.
5. Đối chiếu README của phần đang sửa với code hiện tại.

Tài liệu nguồn:

- [SRS](../SyncStream%20%E2%80%94%20%C4%90%E1%BA%B7c%20t%E1%BA%A3%20y%C3%AAu%20c%E1%BA%A7u%20ph%E1%BA%A7n%20m%E1%BB%81m%20%28SRS%29.md)
- [Kiến trúc AWS](../SyncStream%20%E2%80%94%20Ki%E1%BA%BFn%20tr%C3%BAc%20cloud%20tr%C3%AAn%20AWS.md)
- [Tổng quan đã làm](../tong-quan-da-lam.md)
- [README frontend](../../frontend/README.md)
- [README backend](../../backend/README.md)

SRS và kiến trúc trong repo là bản xuất từ nguồn của Lead. AGENTS.md yêu cầu không tự sửa hai bản Markdown này. Nếu phát hiện sai hoặc thiếu, ghi nhận và báo đúng người phụ trách.

Không coi một đoạn hướng dẫn cũ trong README là bằng chứng mọi tính năng vẫn chưa có; kiểm tra source và phần cập nhật trong tổng quan trước khi kết luận.

## 7.3. Giao việc đủ cụ thể

Một yêu cầu tốt mô tả được mục tiêu, phạm vi, điều kiện hoàn thành và giới hạn thao tác. Không cần mô tả cách viết từng dòng code, nhưng cần đủ để agent biết thế nào là xong.

Mẫu cho giao diện:

```text
Đọc AGENTS.md và README frontend trước.
Mục tiêu: làm trang danh sách lớp dễ dùng trên điện thoại.
Phạm vi: component/style liên quan trong frontend.
Giữ: tiếng Việt, hợp đồng API và cơ chế phân quyền hiện tại.
Xem thử bằng mock, kiểm tra kích thước mobile và desktop.
Báo file sửa, kết quả kiểm tra thật và phần chưa kiểm được.
Chưa commit, push hoặc deploy.
```

Mẫu cho tài liệu:

```text
Viết hướng dẫn Windows trong docs, dùng PowerShell.
Đối chiếu lệnh với README và cấu hình hiện tại.
Tách mock, seed local và AWS thật.
Không sửa code, lockfile, AGENTS.md hoặc tài liệu thiết kế gốc.
Kiểm tra liên kết nội bộ và cú pháp đoạn lệnh.
Không thực thi các ví dụ cài đặt/ghi dữ liệu chỉ để kiểm tra văn bản.
```

Mẫu cho lỗi API:

```text
Endpoint và method:
Môi trường: local hay AWS:
Xác thực: debug hay Cognito:
Request đã bỏ token/bí mật:
Response status và lỗi:
Kết quả mong đợi:
Phạm vi được phép sửa:
```

Các mẫu không thay thế việc cấp quyền thật cho công việc. Agent cần làm trong phạm vi yêu cầu đã được thống nhất, không suy ra rằng một câu hỏi về thiết kế cho phép đổi hạ tầng.

## 7.4. Giữ phạm vi và hợp đồng chung

AGENTS.md mục 7 yêu cầu không sửa lan sang phần khác chỉ vì phát hiện một vấn đề ngoài nhiệm vụ. Báo vấn đề ngoài phạm vi để nhóm quyết định.

Những thay đổi cần đặc biệt đối chiếu thiết kế/Lead:

| Nội dung | Vì sao ảnh hưởng nhiều phần? |
| --- | --- |
| Model API và OpenAPI | Frontend, backend và các client dùng cùng hợp đồng. |
| Schema PostgreSQL | Ảnh hưởng migration, truy vấn, dữ liệu và pipeline. |
| Ba trạng thái buổi | API, dispatcher, reconciler và UI phụ thuộc chung. |
| Đường dẫn S3 | Ghi hình, pipeline, replay và quyền truy cập dùng chung. |
| JSON transcript/summary | Các bước xử lý và màn hình đọc cùng cấu trúc. |

Không gộp ba trạng thái thành một cột, sửa endpoint hoặc đổi tên trường chỉ để một màn hình hết lỗi. Kiểm tra nguyên nhân và ràng buộc trước.

Nếu đổi schema được duyệt, thêm migration mới theo mục 7; không sửa migration đã chạy. Nếu đổi hợp đồng API được duyệt, cập nhật OpenAPI và kiểu frontend theo quy trình repo. Hướng dẫn local không yêu cầu thực hiện các thay đổi đó.

Hai nơi chứa logic dùng chung `FINALIZE_RECORDING_SQL` và `pipeline_input` được AGENTS.md nêu rõ; thay đổi liên quan cần đối chiếu cả backend và dispatcher. Đây là ví dụ vì sao agent phải đọc quy tắc trước khi sửa một hàm có vẻ cục bộ.

## 7.5. Git: tách việc và bảo toàn thay đổi

Trước khi sửa:

```powershell
git status --short --branch
git branch --show-current
git diff --stat
```

Nếu có file người dùng đang sửa, giữ nguyên chúng và xác định phần thuộc nhiệm vụ. Không dùng reset, checkout hoặc clean để làm thư mục sạch mà chưa hiểu dữ liệu nào sẽ mất.

Theo CONTRIBUTING.md, công việc dùng nhánh theo mã việc trong sheet, `main` phải luôn deploy được và không push thẳng lên `main`. Khi chưa có mã việc, thống nhất với nhóm trước khi đặt tên commit/PR chính thức; không tự bịa mã nghiệm thu.

Tài liệu cũng cần review. Một thay đổi chỉ thêm Markdown thường không đổi runtime, nhưng lệnh sai trong tài liệu có thể làm người đọc thao tác sai sau này. Vì vậy kiểm tra hướng dẫn vẫn là phần đóng góp thực tế.

### Commit và push

AGENTS.md yêu cầu chỉ commit khi người dùng bảo. Trước commit cần kiểm tra diff staged, không thêm mọi file lạ vào cùng commit.

```powershell
git diff --name-only
git diff --cached --stat
git diff --cached
```

`git diff` không hiển thị nội dung file mới chưa được theo dõi; cần mở đọc file mới và xem `git status`. File untracked không có nghĩa là đã được stage hoặc upload.

Commit đứng tên người làm, message tiếng Việt bắt đầu bằng mã việc đúng. Repo không yêu cầu thêm dòng AI attribution; AGENTS.md mục 6 còn quy định không thêm `Co-Authored-By: <AI>` hoặc “Generated with …”. Không mượn danh tính người khác cho phần mình đóng góp.

Push nhánh và mở PR là các bước riêng với việc tạo file local. Mô tả PR phải nêu việc thay đổi, kiểm tra thật và tiêu chí nghiệm thu theo nhiệm vụ. Theo CONTRIBUTING.md, PR cần ít nhất một người duyệt; Lead duyệt phần infra/pipeline.

## 7.6. Bí mật và nội dung không được đưa vào repo

Theo AGENTS.md mục 5 và CONTRIBUTING.md:

- Không commit `.env`, private key, API key, AWS secret key, token hoặc `cdk.out/`.
- Không đọc giá trị secret chỉ để viết hướng dẫn hoặc kiểm tra cấu hình.
- Không in stream key, chat token hoặc khóa ký vào terminal/log để chụp báo cáo.
- Không đặt secret vào `VITE_*` vì đó là cấu hình frontend.
- Không tự đăng nhập thay người dùng khi quy tắc repo yêu cầu người dùng thực hiện.

Phân biệt cấu hình công khai như region/user pool ID với bí mật như mật khẩu hay khóa ký. Khi nhờ hỗ trợ, thường chỉ cần tên biến bị thiếu, endpoint và lỗi; không cần gửi giá trị bí mật.

Nếu phát hiện có dữ liệu nhạy cảm trong diff, dừng việc chuẩn bị upload phần đó và xử lý theo người phụ trách. Không coi `.gitignore` là công cụ xóa lịch sử: file đã từng được theo dõi cần đánh giá riêng.

## 7.7. AWS: thao tác đúng kênh và đúng quyền

AGENTS.md mục 2 yêu cầu agent thao tác AWS qua AWS MCP. Đầu phiên AWS cần xác minh danh tính bằng STS qua công cụ được quy định; account phải là `505464394550`, đúng IAM user và không phải root. Region tài nguyên là `ap-south-1`.

Địa chỉ MCP có thể có region khác; không suy ra đó là region tài nguyên. Khi công cụ lỗi hoặc phiên đăng nhập hết hạn, làm theo hướng dẫn gốc thay vì tự chuyển qua AWS CLI.

Mục 2 có danh sách ngoại lệ terminal cụ thể cho những công cụ cần credential trên máy. Đọc danh sách gốc trước khi dùng; ngoại lệ không có nghĩa mọi lệnh `aws` đều được phép.

Viết hoặc sửa tích hợp AWS cần tra tài liệu theo công cụ quy định trong repo. Không giả lập kết quả STS hoặc log thành công khi công cụ không sẵn sàng.

### Hạ tầng và chi phí

Theo AGENTS.md mục 3–4:

- Hạ tầng đi qua CDK, không tạo/sửa thủ công để thay quy trình.
- Chuẩn bị diff để người dùng review trước deploy; deploy cần đồng ý rõ ràng.
- Diff có replace/destroy hoặc liên quan Network/Data cần dừng và báo Lead theo quy tắc gốc.
- Không chạy `cdk destroy`, xóa stack, bucket, RDS hoặc snapshot của môi trường dev.
- Không tự tạo cấu hình đắt tiền hoặc chạy thử hàng loạt ngoài phạm vi được duyệt.
- Tài nguyên thử và dữ liệu thử cần được dọn theo bài thử, đồng thời báo đã dọn gì.
- Kết thúc phiên AWS cần tuân thủ quy định tắt môi trường, trừ khi người dùng yêu cầu để chạy tiếp.

Những nghĩa vụ này áp dụng trong bối cảnh môi trường AWS được làm việc và có quyền phù hợp. Một nhiệm vụ chỉ chỉnh Markdown không phải lý do tự thao tác hoặc tắt môi trường dùng chung ngoài phạm vi nhiệm vụ.

Không chép con số chi phí cũ thành cam kết chi phí hiện tại. Nếu cần báo tài nguyên đang tốn tiền, phải có dữ liệu kiểm tra thật từ môi trường.

## 7.8. Kiểm tra trước khi báo hoàn tất

Theo AGENTS.md mục 8, dùng kiểm tra tương ứng phần sửa và báo kết quả thật.

| Phần | Nội dung cần xác minh |
| --- | --- |
| Tài liệu | Lệnh đúng shell, thư mục rõ, liên kết tồn tại, ví dụ khớp code, không lộ bí mật. |
| Frontend | TypeScript, lint, test, build; kiểm tra trình duyệt nếu thay giao diện. |
| Backend | Test liên quan, Docker/DB test nếu yêu cầu; đọc cả số skip. |
| Pipeline | Test đúng phần và fixture tương ứng. |
| Infra | Synth/diff theo quy trình, chưa đồng nghĩa đã được phép deploy. |
| AWS thật | Luồng thực tế, log và cleanup theo bài thử được duyệt. |

Lệnh cụ thể nằm trong quy tắc gốc và các README. Không tắt test, sửa assertion hoặc skip chỉ để làm báo cáo xanh khi chưa hiểu lỗi.

Với tài liệu, kiểm tra cú pháp PowerShell chỉ xác nhận đoạn lệnh parse được. Nó không xác nhận mạng, UAC, database, token hoặc AWS thật thành công. Báo rõ giới hạn đó.

## 7.9. Mẫu bàn giao

```text
Đã thay đổi:
- File và mục đích.

Đã kiểm tra:
- Lệnh/phép kiểm tra, kết quả thực tế.

Chưa kiểm được:
- Giới hạn và nguyên nhân.

Git:
- Nhánh hiện tại; đã/chưa commit, push, mở PR.

Môi trường:
- Server/container local còn chạy.
- AWS đã thao tác gì, tài nguyên thử đã dọn gì và trạng thái đã xác minh.
```

Không ghi “đã test đầy đủ” nếu chỉ xem diff. Không ghi “không ảnh hưởng gì” cho thay đổi rộng chưa được kiểm tra. Với thay đổi chỉ thêm tài liệu, nói rõ file nào thêm/sửa và source ứng dụng có thay đổi hay không.

Tiếp theo: [xử lý lỗi và quy trình hằng ngày](08-xu-ly-loi-va-quy-trinh-hang-ngay.md).
