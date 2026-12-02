# 5. Chạy và phát triển frontend

[Mục lục](../chay-local-windows.md) | [Trước: Backend](04-backend.md) | [Tiếp: API](06-api.md)

## 5.1. Frontend gồm những gì?

Frontend dùng React, TypeScript và Vite. React tổ chức giao diện thành component; TypeScript giúp kiểm tra kiểu; Vite chạy dev server và tạo bản build.

Các mốc cần phân biệt:

- Cài dependencies thành công chưa có nghĩa giao diện mở được.
- Vite khởi động thành công chưa có nghĩa mọi trang biên dịch không lỗi.
- Trang đăng nhập mở được chưa có nghĩa cấu hình Cognito hoặc backend đúng.
- Mock thao tác được chưa chứng minh API thật lưu được dữ liệu.

Đọc cùng [README frontend](../../frontend/README.md), `frontend/package.json`, `frontend/src/config.ts` và `frontend/vite.config.ts` khi cần đối chiếu cấu hình thực tế.

## 5.2. Cài dependencies

Trong terminal frontend:

```powershell
Set-Location 'D:\CloudComputing\syncstream\frontend'
node --version
npm.cmd --version
npm.cmd ci
```

Node phải đáp ứng yêu cầu trong `package.json`, hiện từ 22.12.0. Cài đặt sử dụng lockfile npm của repo. Dừng dev server trước khi cài lại vì `npm ci` xây dựng lại `node_modules`.

Sau khi cập nhật code có dependency mới, cài lại trước khi chẩn đoán lỗi import. Không sửa tên import hoặc xóa tính năng chỉ vì máy chưa cài package mới.

## 5.3. Chế độ mock: bắt đầu dễ nhất

```powershell
$env:VITE_MOCK = '1'
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Giữ terminal chạy và mở [http://127.0.0.1:5173](http://127.0.0.1:5173). `--strictPort` giúp báo lỗi nếu cổng đã có server, thay vì tự chuyển sang cổng khác khiến bạn xem nhầm phiên.

`dev:mock` trong repo dùng cú pháp biến môi trường kiểu shell Unix. Trên PowerShell, dùng `$env:VITE_MOCK` rồi gọi `dev` như trên. `npm.cmd` tránh lỗi policy đối với `npm.ps1`.

Mock bỏ qua việc đăng nhập Cognito theo nhánh phát triển và xử lý request qua fixture. Nó không yêu cầu backend local. Khi mock bật, đổi API proxy không khiến các request mock tự chuyển sang backend.

### Các trang mẫu để khám phá

| Màn hình | URL path |
| --- | --- |
| Danh sách lớp | `/` |
| Lịch chung | `/calendar` |
| Trang chủ lớp mẫu | `/classes/cloud` |
| Danh sách buổi của lớp | `/classes/cloud/sessions` |
| Lịch lớp | `/classes/cloud/calendar` |
| Trực tiếp, giáo viên | `/sessions/live?role=teacher` |
| Trực tiếp, sinh viên | `/sessions/live?role=student` |
| Buổi READY | `/sessions/ready` |
| Buổi chờ | `/sessions/scheduled` |
| Buổi xử lý | `/sessions/processing` |
| Đăng nhập | `/login` |

Các ID dễ đọc như `cloud`, `live`, `ready` thuộc fixture mock. Không dùng chúng làm UUID cho backend thật.

### Vai trò và dữ liệu mock

Mặc định là giáo viên. Thử `/?role=student` hoặc bộ chọn vai trò của mock nếu màn hình cung cấp. Vai trò được lưu theo cơ chế mock của phiên; khi hành vi khó hiểu, ghi rõ URL và vai trò đang thử.

Các mã lớp mock: `CLOUD6`, `WEB202`, `DATA26`. Chat, tạo lớp hoặc tạo buổi trong mock chỉ mô phỏng các hành vi fixture có hỗ trợ. Dữ liệu trong bộ nhớ được đặt lại khi reload.

Mock không chứng minh IVS hoạt động. Video công khai thử nghiệm có thể không phát được vì nguồn video, SDK, trình duyệt hoặc mạng. Phân biệt lỗi phát video với lỗi bố cục player.

## 5.4. Chế độ thật và cấu hình Cognito

Frontend thật dùng Amplify/Cognito. Cấu hình công khai cần có:

| Biến | Ý nghĩa |
| --- | --- |
| `VITE_COGNITO_USER_POOL_ID` | User pool chứa tài khoản đăng nhập. |
| `VITE_COGNITO_CLIENT_ID` | App client phù hợp của pool. |
| `VITE_AWS_REGION` | Region cấu hình frontend. |
| `VITE_DEV_API_PROXY` | Đích proxy `/api` của Vite khi phát triển. |

Nếu chưa có giá trị, lấy cấu hình công khai được nhóm cung cấp; không đoán ID hoặc lấy từ project không liên quan. Không cần chia sẻ mật khẩu tài khoản để người khác cấu hình các định danh này.

Trong editor, tạo hoặc bổ sung `frontend/.env.local`. Giữ các giá trị đã có nếu còn cần dùng:

```dotenv
VITE_DEV_API_PROXY=http://127.0.0.1:8000
VITE_COGNITO_USER_POOL_ID=<user-pool-id-cua-nhom>
VITE_COGNITO_CLIENT_ID=<app-client-id-cua-nhom>
VITE_AWS_REGION=ap-south-1
```

Thay `<...>` trước khi chạy. Đây là nội dung file, không phải đoạn lệnh PowerShell. Không đặt mật khẩu, access token, AWS secret key hoặc khóa AI trong biến `VITE_*`, vì các giá trị frontend có thể được đưa ra trình duyệt.

`.env.local` được Git bỏ qua theo cấu hình repo. Kiểm tra khi cần:

```powershell
git check-ignore .env.local
git status --short
```

Một file được ignore không có nghĩa nội dung của nó an toàn để chụp hoặc gửi công khai. Chỉ cung cấp tên biến và lỗi cần chẩn đoán.

## 5.5. Chọn backend local hoặc môi trường nhóm

### Backend local

Backend phải đang chạy theo [chương 4](04-backend.md). Cấu hình proxy trong `.env.local` trỏ tới `http://127.0.0.1:8000`.

Dừng Vite bằng `Ctrl+C`. Trong terminal frontend:

```powershell
$env:VITE_MOCK = '0'
Remove-Item Env:VITE_DEV_API_PROXY -ErrorAction SilentlyContinue
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Lệnh `Remove-Item` chỉ xóa biến môi trường proxy của terminal hiện tại nếu có, để cấu hình file được dùng. Nó không xóa file hoặc database.

Theo [Vite](https://vite.dev/guide/env-and-mode), biến đã tồn tại trong môi trường tiến trình có ưu tiên hơn file `.env`. Vì vậy sửa file mà proxy vẫn cũ có thể do terminal còn giữ biến cũ. Khởi động lại server sau khi đổi cấu hình.

### Backend môi trường nhóm

Dùng URL được nhóm xác nhận trong `VITE_DEV_API_PROXY`. Mặc định hiện được khai báo trong `vite.config.ts`, nhưng việc có URL không chứng minh môi trường đang bật hoặc sẵn sàng.

Xác nhận rõ đích trước khi tạo/sửa dữ liệu. Hướng dẫn này không tự bật, deploy hay kiểm tra tài nguyên AWS thay nhóm.

### Cách xác minh proxy

Với backend debug local đang chạy, từ terminal kiểm tra:

```powershell
Invoke-RestMethod 'http://127.0.0.1:5173/api/classes' -Headers @{ 'X-Debug-Role' = 'teacher' }
```

Request này kiểm tra đường Vite → backend và được gửi trực tiếp bằng PowerShell. Nó không chứng minh frontend đã đăng nhập hay UI đã gửi cùng header.

Trong trình duyệt, mở Developer Tools → Network để xem đường request và status code khi thao tác. Giao diện gọi `/api` qua Vite có thể không hiển thị cổng 8000 trực tiếp; đó là vai trò của proxy.

## 5.6. Giới hạn khi frontend Cognito gặp backend debug

Frontend thật xác định người dùng từ Cognito và gửi access token. Backend `DEBUG_AUTH=1` ưu tiên cơ chế debug và mặc định dùng học sinh mẫu khi không có `X-Debug-Role`.

Frontend hiện không tự chuyển role Cognito thành header debug. Vì vậy có thể web hiển thị tên giáo viên thật nhưng API local xử lý theo học sinh seed. Đây là hai cơ chế xác thực đang ghép cho phát triển, không phải bằng chứng phân quyền production sai.

Để thử quyền debug rõ ràng, dùng request trong [chương API](06-api.md). Để kiểm tra tích hợp xác thực thật, cần backend tắt debug, cấu hình Cognito phù hợp và dữ liệu enrollment đúng; thống nhất với nhóm trước khi chuyển bài thử.

## 5.7. Video xem lại và cookie khi chạy local

Theo thiết kế hiện tại, playback replay có thể dùng signed cookie CloudFront với domain/path cụ thể và thuộc tính bảo vệ cookie. Proxy API qua localhost không tự biến localhost thành domain CloudFront.

Nếu transcript và summary hiển thị nhưng video bị từ chối, kiểm tra response playback, cookie, domain và request media. Không kết luận backend database hỏng chỉ vì video không phát.

Seed chứa metadata mẫu; nó không tạo video trên S3. Một buổi READY local có thể dùng để học giao diện dữ liệu nhưng không có media thật để phát.

## 5.8. Sửa thiết kế theo từng bước

Các vị trí thường gặp:

| Vị trí | Nội dung |
| --- | --- |
| `src/styles.css` | Token và style dùng chung. |
| `src/components/` | Component tái sử dụng, layout, player, chat, panel. |
| `src/pages/` | Màn hình lớp, buổi học, lịch và đăng nhập. |
| `src/App.tsx` | Các route. |
| `src/api/client.ts` | Wrapper gọi API. |
| `src/mock/` | Dữ liệu và hành vi mock. |

Quy trình cho một thay đổi giao diện:

1. Mở màn hình trong mock và chọn đúng role.
2. Nêu mục tiêu cụ thể: dễ đọc hơn, nút chính rõ hơn, hoặc bố cục mobile gọn hơn.
3. Tìm component/style liên quan.
4. Sửa một nhóm nhỏ rồi lưu để xem cập nhật.
5. Kiểm tra màn hình liên quan khi sửa token/style chung.
6. Thử bàn phím, focus, dialog và trạng thái tải/lỗi nếu phần sửa ảnh hưởng tương tác.
7. Chạy kiểm tra phù hợp trước khi báo hoàn tất.

Giữ giao diện tiếng Việt và phong cách dự án theo [README frontend](../../frontend/README.md). Không sửa API hoặc quyền chỉ để một nút hiện theo ý muốn.

## 5.9. Kiểm tra frontend

Trong terminal khác tại `frontend/`:

```powershell
npx.cmd tsc --noEmit
npm.cmd run lint
npm.cmd test
npm.cmd run build
```

Ý nghĩa:

- TypeScript kiểm tra lỗi kiểu.
- Lint kiểm tra quy tắc source.
- Test kiểm tra hành vi được test mô tả.
- Build kiểm tra quá trình tạo bản phân phối.

Build không đồng thời chứng minh tài khoản thật, API thật, video và AI đã chạy. Ghi riêng kiểm tra trình duyệt và kiểm tra tích hợp thực sự đã làm.

E2E theo cấu hình repo:

```powershell
npm.cmd run test:e2e
```

Nếu thiếu browser của Playwright, xem lỗi và [README frontend](../../frontend/README.md) trước khi cài thêm. Không đánh dấu e2e đạt nếu chỉ build thành công.

## 5.10. Dừng server và đọc lỗi

Dừng bằng `Ctrl+C`. Khi mở lại, đặt lại biến mock/proxy theo đúng chế độ. Nếu cổng 5173 đã có server, tìm phiên đó trước khi tạo thêm server trên cổng khác.

| Lỗi | Điểm cần xem |
| --- | --- |
| Không tìm thấy package | Dependencies đã được cài theo lockfile mới chưa? |
| Trang trắng | Console, lỗi import và `src/config.ts`. |
| Thiếu cấu hình Cognito | `.env.local`, giá trị thật và khởi động lại Vite. |
| Không thấy dữ liệu seed | Mock, proxy, tài khoản backend và database đích. |
| API 401 | Access token và cơ chế xác thực backend. |
| API 403/404 | Role và enrollment; không sửa UI để bỏ qua quyền. |
| Media lỗi riêng | Playback, cookie, nguồn media và phụ thuộc AWS. |

Tiếp theo: [học và kiểm tra API](06-api.md).
