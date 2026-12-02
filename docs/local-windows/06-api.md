# 6. Hiểu và thử API

[Mục lục](../chay-local-windows.md) | [Trước: Frontend](05-frontend.md) | [Tiếp: Quy tắc cho agent](07-quy-tac-cho-agent.md)

## 6.1. API là gì?

API là điểm giao tiếp giữa client và backend. Một request HTTP thường gồm method, URL, header và có thể có body. Response gồm status code, header và nội dung, thường là JSON.

Ví dụ: `GET /api/classes` yêu cầu danh sách lớp của người gọi. API không trả mọi lớp trong database chỉ vì endpoint hoạt động.

| Method | Ý nghĩa thường gặp trong dự án |
| --- | --- |
| GET | Đọc dữ liệu hoặc lấy thông tin/URL. |
| POST | Tạo dữ liệu hoặc thực hiện tác vụ. |
| PATCH | Sửa một phần tài nguyên. |
| PUT | Gửi nội dung thay thế/cập nhật theo hợp đồng endpoint. |
| DELETE | Xóa tài nguyên theo quyền. |

Method không đủ để xác định một request có gọi AWS hay không. GET playback/broadcast và POST chat-token đều có thể liên quan dịch vụ bên ngoài hoặc dữ liệu nhạy cảm.

Hợp đồng thiết kế ở SRS mục 6, đặc biệt 6.1 và 6.6. Khi thử phiên bản đang chạy, đối chiếu Swagger/OpenAPI của chính backend đó với `backend/app/models.py` và router tương ứng.

## 6.2. Điều kiện chạy các ví dụ

Các lệnh chương này dành cho **backend local ở 127.0.0.1:8000**, đã migration/seed và bật `DEBUG_AUTH=1` theo [chương backend](04-backend.md).

Mở terminal kiểm tra riêng, không dùng terminal Uvicorn đang bận giữ server. Đặt các giá trị chung trước:

```powershell
$baseUri = 'http://127.0.0.1:8000'
$teacherHeaders = @{ 'X-Debug-Role' = 'teacher' }
$studentHeaders = @{ 'X-Debug-Role' = 'student' }
$classId = '10000000-0000-0000-0000-000000000001'
$readySessionId = '20000000-0000-0000-0000-000000000001'
```

Hai UUID là dữ liệu seed hiện tại. Nếu bạn dùng dữ liệu khác, lấy ID thật từ response danh sách thay vì đoán hoặc dùng ID mock `cloud`/`ready`.

Không đổi `$baseUri` sang môi trường nhóm rồi chạy lại tất cả các ví dụ, đặc biệt phần tạo dữ liệu. Mục tiêu ở đây là học API local.

## 6.3. Swagger và OpenAPI

Mở [http://127.0.0.1:8000/api/docs](http://127.0.0.1:8000/api/docs). Mỗi endpoint có method, path, mô tả, tham số, request schema và response schema.

Cách thử:

1. Chọn endpoint cần đọc.
2. Xem required field và kiểu dữ liệu trước.
3. Chọn **Try it out**.
4. Điền ID/role phù hợp nếu form có tham số debug.
5. Kiểm tra URL và body.
6. Chọn **Execute**, đọc cả status code và response body.

Nếu Swagger hiển thị thông tin xác thực hoặc mô tả còn từ giai đoạn cũ, dùng code và OpenAPI hiện tại để đối chiếu. `GET /healthz` là endpoint công khai nhưng được ẩn khỏi schema docs.

OpenAPI đang chạy ở `/api/openapi.json`; file `backend/openapi.json` là snapshot trong repo. Nếu hai bản khác nhau, xác định đúng phiên bản server trước khi sửa hợp đồng.

## 6.4. Bắt đầu bằng health và dữ liệu chỉ đọc

```powershell
Invoke-RestMethod "$baseUri/healthz"
$classes = @(Invoke-RestMethod "$baseUri/api/classes" -Headers $teacherHeaders)
$classes | Select-Object id,name,join_code,my_role
```

Health mong đợi `ok=True`. Danh sách lớp mong đợi có lớp seed nếu seed đã chạy đúng database và người gọi đúng tài khoản mẫu.

`Invoke-RestMethod` chuyển JSON thành object PowerShell. Dùng `@(...)` để xử lý kết quả danh sách nhất quán khi có không, một hoặc nhiều phần tử. Để xem cấu trúc sâu:

```powershell
$classes | ConvertTo-Json -Depth 8
```

Không dùng cách in toàn bộ response này cho endpoint có token, stream key hoặc signed URL. Chỉ đọc những trường cần thiết.

## 6.5. Thử vai trò và enrollment

```powershell
Invoke-RestMethod "$baseUri/api/classes" -Headers $studentHeaders |
    Select-Object id,name,join_code,my_role
```

Trong lớp seed, giáo viên mẫu có `my_role=teacher`, học sinh có `my_role=student`. Mã lớp chỉ trả cho giáo viên theo model/logic hiện tại; học sinh có thể nhận `join_code=null`.

`X-Debug-Role` chỉ được áp dụng khi server bật debug. Ở chế độ Cognito thật, header này không thay thế access token.

`X-Debug-User` đổi định danh thử nhưng không tự ghi danh người đó vào lớp. Vì vậy không thể kết luận “đã gửi teacher nên phải đọc được mọi lớp”. Quyền trong lớp dựa vào enrollment.

Ở chế độ thật, API dùng **access token**, không dùng ID token thay thế. Đăng nhập frontend và cấu hình JWT backend phải cùng môi trường phù hợp.

## 6.6. Đọc buổi, trạng thái và transcript

```powershell
$sessions = @(Invoke-RestMethod "$baseUri/api/classes/$classId/sessions" -Headers $teacherHeaders)
$sessions | Select-Object id,title,scheduled_at
Invoke-RestMethod "$baseUri/api/sessions/$readySessionId" -Headers $teacherHeaders
Invoke-RestMethod "$baseUri/api/sessions/$readySessionId/status" -Headers $teacherHeaders
$transcript = Invoke-RestMethod "$baseUri/api/sessions/$readySessionId/transcript" -Headers $teacherHeaders
$transcript.chunks | Select-Object -First 3 no,start_s,end_s,text
```

Các mốc `start_s`, `end_s` tính bằng giây trong nội dung. `no` là số đoạn. Không nhầm chúng với timestamp ngày giờ hoặc ID của buổi.

### Ba trạng thái độc lập

| Trường | Giá trị |
| --- | --- |
| `session_status` | `SCHEDULED`, `LIVE`, `ENDED` |
| `recording_status` | `NONE`, `RECORDING`, `RECORDED`, `RECORDING_FAILED` |
| `processing_status` | `NOT_STARTED`, `PROCESSING`, `READY`, `FAILED` |

Buổi ENDED chưa có nghĩa transcript READY. Mất tín hiệu phát cũng không tự đồng nghĩa buổi ENDED; `stream_online` mô tả tín hiệu riêng. Đây là nội dung SRS 6.1, không gộp ba cột thành một trạng thái khi viết client hoặc tài liệu.

Endpoint transcript trả 409 khi dữ liệu chưa sẵn sàng. Không đổi trạng thái trong database chỉ để bỏ qua lỗi; chọn buổi READY đúng cho bài thử.

## 6.7. Tạo lớp local bằng JSON

Phần này **ghi dữ liệu vào database local**. Chỉ thực hiện khi muốn tạo lớp thử và `$baseUri` vẫn là địa chỉ local ở mục 6.2.

```powershell
$body = @{ name = 'Lớp thử API trên máy' } | ConvertTo-Json
$bodyBytes = [System.Text.Encoding]::UTF8.GetBytes($body)
$createdClass = Invoke-RestMethod "$baseUri/api/classes" -Method Post -Headers $teacherHeaders -ContentType 'application/json; charset=utf-8' -Body $bodyBytes
$createdClass | Select-Object id,name,join_code,my_role
```

JSON được tạo bằng `ConvertTo-Json`, tránh ghép chuỗi thủ công làm sai dấu nháy. Chuyển thành UTF-8 giúp giữ tiếng Việt rõ ràng khi dùng các phiên bản PowerShell khác nhau.

Endpoint tạo lớp hiện trả 201. Tạo lớp không phải tạo buổi: POST tạo buổi có thể cấp tài nguyên IVS/chat thật, nên không dùng nó cho bài tập chỉ học database.

Nếu chạy lệnh tạo lớp nhiều lần, có thể có nhiều lớp thử. Không lặp đi lặp lại để kiểm tra mạng; xem request/response và danh sách lớp trước. Seed không tự xóa các lớp thử này.

## 6.8. Học sinh tham gia lớp vừa tạo

Chỉ chạy sau mục 6.7 trong cùng terminal:

```powershell
$joinBody = @{ join_code = $createdClass.join_code } | ConvertTo-Json
$joinBytes = [System.Text.Encoding]::UTF8.GetBytes($joinBody)
Invoke-RestMethod "$baseUri/api/classes/join" -Method Post -Headers $studentHeaders -ContentType 'application/json; charset=utf-8' -Body $joinBytes
Invoke-RestMethod "$baseUri/api/classes" -Headers $studentHeaders |
    Select-Object id,name,my_role
```

Phép thử này giúp quan sát sự khác nhau giữa role người dùng và role trong lớp. Đừng ghi lại mã lớp thật của môi trường nhóm trong tài liệu công khai.

## 6.9. Nhóm endpoint và phụ thuộc

| Nhóm | Endpoint tiêu biểu | Chú ý |
| --- | --- | --- |
| Lớp | `GET/POST /api/classes`, `POST /api/classes/join` | Quyền người dùng và dữ liệu PostgreSQL. |
| Buổi | `GET/POST /api/classes/{id}/sessions` | POST tạo buổi có thể cấp IVS/chat. |
| Nội dung buổi | `GET /api/sessions/{id}`, `/status`, `/transcript` | Quyền thành viên và điều kiện trạng thái. |
| Phát | `GET .../broadcast`, `POST .../end` | Khóa phát hoặc tác động luồng/pipeline; không dùng như health check. |
| Xem | `GET .../playback` | Token/signed cookie, domain và media thật. |
| Chat | `POST .../chat-token` | IVS Chat và capability; token không phải nội dung để chia sẻ. |
| AI | `POST .../ask`, `GET /api/classes/{id}/search` | Transcript, hợp đồng request và dịch vụ AI. |
| Học phần | `GET/POST /api/classes/{id}/modules`, `PATCH/DELETE /api/modules/{id}` | Tạo/sửa/xóa theo quyền giáo viên lớp. |
| Nội dung học phần | `POST /api/modules/{id}/items`, `PATCH/DELETE /api/module-items/{id}` | Loại nội dung và quan hệ với lớp. |
| File | `POST /api/classes/{id}/uploads`, `GET /api/module-items/{id}/file` | URL ký sẵn và bucket tài liệu; không đồng nghĩa file đi qua backend. |
| Bài nộp | `PUT /api/module-items/{id}/submission`, `GET .../submissions` | Quyền học sinh/giáo viên và file liên quan. |
| Chấm bài | `PATCH /api/submissions/{id}`, `GET .../file` | Quyền giáo viên hoặc chủ bài theo endpoint. |

Đây là bản đồ đọc, không phải hướng dẫn gửi mọi request. Xem schema và phần mô tả của endpoint trước khi dùng. Không tự mở rộng hoặc sửa hợp đồng để khớp một ví dụ sai.

## 6.10. Đọc status code

| Mã | Diễn giải cần kiểm tra |
| --- | --- |
| 200 | Request thành công; vẫn đọc nội dung để biết dữ liệu gì được trả. |
| 201 | Đã tạo tài nguyên theo endpoint. |
| 401 | Thiếu/sai/hết hạn token hoặc cấu hình xác thực. |
| 403 | Người gọi không có quyền thực hiện hành động. |
| 404 | Không tồn tại hoặc không có quyền thấy tài nguyên theo thiết kế. |
| 409 | Trạng thái hiện tại chưa cho phép thao tác. |
| 422 | Path/query/body/header không đáp ứng validation hoặc điều kiện dữ liệu. |
| 500 | Lỗi backend cần xem traceback. |
| 502 | Có thể là lỗi gateway/dịch vụ bên ngoài theo endpoint. |
| 503 | Dịch vụ chưa xử lý được, ví dụ AI hoặc giới hạn đồng thời theo implementation. |

Không sửa frontend để ẩn lỗi 403 rồi coi như đã sửa quyền. Không xem 404 là bằng chứng chắc chắn record đã bị xóa; API có thể dùng 404 để không lộ tài nguyên người ngoài lớp.

Với 422, đọc trường `loc`, `msg`, `type` nếu response cung cấp. Sai UUID, tên rỗng, thiếu trường và thời gian sai định dạng là những nguyên nhân khác nhau.

## 6.11. Thu thập lỗi PowerShell

Ví dụ thử một request chỉ đọc trong khối bắt lỗi:

```powershell
try {
    Invoke-RestMethod "$baseUri/api/classes" -Headers $teacherHeaders -ErrorAction Stop
} catch {
    Write-Output $_.Exception.Message
    if ($_.ErrorDetails.Message) {
        Write-Output $_.ErrorDetails.Message
    }
}
```

Cách lấy body/status chi tiết khác nhau giữa Windows PowerShell và PowerShell mới. Nếu cần xem đầy đủ, dùng Swagger hoặc Network của trình duyệt rồi che dữ liệu riêng trước khi gửi hỗ trợ.

Không đưa bearer token, cookie, stream key, signed URL hoặc nội dung bài học riêng vào issue/log công khai. Thông tin thường đủ là method, path đã bỏ dữ liệu riêng, status, lỗi và thời điểm.

## 6.12. Phân biệt kiểm tra trực tiếp và proxy

- Gọi `http://127.0.0.1:8000/api/classes` kiểm tra backend trực tiếp.
- Gọi `http://127.0.0.1:5173/api/classes` kiểm tra thêm Vite proxy.
- Thao tác trên frontend thật kiểm tra thêm Cognito, logic UI và request wrapper.
- Thao tác trên mock không kiểm tra backend.

Hãy báo chính xác phép thử đã làm. Không dùng kết quả một tầng để khẳng định mọi tầng đều thành công. Xem tiếp [quy tắc làm việc với agent](07-quy-tac-cho-agent.md) hoặc [chẩn đoán lỗi](08-xu-ly-loi-va-quy-trinh-hang-ngay.md).
