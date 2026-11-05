# SyncStream web

React 18 + Vite + TypeScript strict. Giao diện tiếng Việt cho giảng viên và sinh viên; API cùng origin tại `/api`.

## Cài đặt và chạy

Yêu cầu Node.js >= 22.12 và npm.

```sh
cd frontend
npm ci
npm run dev
```

Mở URL Vite in trên terminal (mặc định `http://localhost:5173`). `/api` được proxy đến `VITE_DEV_API_PROXY`, mặc định `https://dq0e5fo2btoub.cloudfront.net`. Không có rewrite đường dẫn, không dùng debug auth header. Có thể ghi đè bằng `frontend/.env.local`:

```dotenv
VITE_DEV_API_PROXY=http://localhost:8000
```

## Build và kiểm tra

```sh
npm run gen:api       # đọc ../backend/openapi.json → src/api/schema.d.ts
npx tsc --noEmit
npm run lint
npm test
npm run build        # kết quả ở dist/
npm run preview      # xem bản build; không có proxy API
```

Types API đã được sinh và đưa vào source; chạy lại `gen:api` sau khi hợp đồng backend thay đổi. Wrapper fetch suy ra kiểu request/response từ `paths`, gửi Cognito **access token**, xử lý 401 về đăng nhập (giữ đường dẫn lớp/buổi học), và hiển thị lỗi tiếng Việt. 404 không phân biệt tài nguyên không tồn tại với tài nguyên ngoài quyền truy cập.

Kiểm thử Vitest dùng dữ liệu giả lập cho điều hướng, đăng ký/xác nhận email, nội dung READY/replay, quyền giảng viên của lớp, hợp đồng fetch, access token, 401/403/404/409/422, vòng đời buổi học, thời gian Việt Nam, polling khi ẩn/hiện tab, làm mới playback token, và token/sự kiện/quyền kiểm duyệt chat.

Kiểm thử trình duyệt tùy chọn dùng Playwright, chặn mọi request ngoài localhost và giả lập ranh giới đăng nhập/chat, giữ wrapper API thật:

```sh
npx playwright install chromium
npm run test:e2e
# Hoặc dùng Chrome đã cài:
PLAYWRIGHT_CHROME_PATH='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm run test:e2e
```

Các kịch bản kiểm tra navigation sinh viên ở 375 px, bố cục giáo viên, ẩn/hiện stream key, quyền kiểm duyệt và trang auth/404. Trong môi trường thực hiện tác vụ, Chrome bị dừng bởi sandbox trước khi chạy kịch bản; chưa xác nhận kiểm thử trình duyệt/ảnh chụp. Không gọi AWS để kiểm thử.

## Biến môi trường

Hai tệp `.env.development` và `.env.production` chứa các định danh công khai:

| Biến                        | Giá trị mặc định                                 |
| --------------------------- | ------------------------------------------------ |
| `VITE_COGNITO_USER_POOL_ID` | `ap-south-1_ptfzU8wIL`                           |
| `VITE_COGNITO_CLIENT_ID`    | `cbe4tg153g8dhckl2fssq238p`                      |
| `VITE_AWS_REGION`           | `ap-south-1`                                     |
| `VITE_DEV_API_PROXY`        | `https://dq0e5fo2btoub.cloudfront.net` (chỉ dev) |

Vite nhúng các giá trị này lúc build; không đặt bí mật trong biến `VITE_*`. `frontend/.gitignore` giữ lại hai tệp env công khai và `.ts` (repo gốc bỏ qua `.env.*` và `.ts` cho media); bỏ qua `.env.local`, `.env.*.local`, `node_modules/`, `dist/`.

Auth dùng Amplify v6, SRP, app client public không secret, email + name khi đăng ký, xác nhận email bằng mã. Vai trò lấy từ `cognito:groups` trong **access token**: có `teacher` là giảng viên, còn lại là sinh viên. Không có bộ chọn vai trò. Trong lớp, còn kiểm tra `ClassOut.my_role` trước khi hiện chức năng giảng viên. Backend vẫn quyết định quyền truy cập. Amplify tự quản lý và làm mới phiên; ứng dụng không lưu thêm token.

## IVS Player và tài nguyên WASM

Plugin nhỏ `ivsAssets()` trong `vite.config.ts` đọc hai tài nguyên từ `node_modules/amazon-ivs-player/dist/assets/`:

- `amazon-ivs-wasmworker.min.js` → `/ivs/amazon-ivs-wasmworker.min.js`.
- `amazon-ivs-wasmworker.min.wasm` → `/ivs/amazonivsplayer.wasm` (tên file được chuẩn hóa theo cấu hình ứng dụng).

Vite dev phục vụ trực tiếp qua middleware; build ghi cùng nội dung vào `dist/ivs/`. `create({ wasmWorker, wasmBinary })` nhận URL cùng origin, có kiểm tra `isPlayerSupported`; player được tải động, hủy khi rời trang, bắt đầu tắt tiếng để đáp ứng autoplay. Package `events` cung cấp EventEmitter cho bản npm IVS Player, thông qua alias Vite. Font Be Vietnam Pro được phục vụ từ package cục bộ, không gọi Google Fonts.

Khi đưa bản build lên hosting, cần trả `.wasm` với `Content-Type: application/wasm`, worker với JavaScript MIME; `/ivs/*` phải trả asset, không trả `index.html`. CloudFront cần giữ `/api/*` về backend, đồng thời hỗ trợ đường dẫn SPA `/classes/*`, `/sessions/*`, `/login`, `/signup`, `/confirm`. Các lưu ý này chỉ là yêu cầu hosting; tác vụ không triển khai hay thay đổi hạ tầng.

Nguồn đối chiếu: [IVS Web Player](https://docs.aws.amazon.com/ivs/latest/LowLatencyUserGuide/web-getting-started.html), [IVS Chat JavaScript SDK](https://docs.aws.amazon.com/ivs/latest/ChatUserGuide/chat-js-using-sdk.html).

## Hành vi và quyết định cần review

- Trang lớp tìm lớp trong `GET /classes`, vì hợp đồng chưa có `GET /classes/{id}`. Trang buổi học cũng lấy danh sách lớp để kiểm tra quyền giảng viên của lớp. Quyền nhóm `teacher` tự nó không đủ để hiện khóa phát của lớp khác.
- Ba trạng thái được hiển thị độc lập. `/status` được poll ngay khi mở trang và mỗi 3 giây sau response; dừng khi tab ẩn, tiếp tục ngay khi hiện, hủy request khi rời trang. Chỉ kết thúc polling khi `ENDED` + (`RECORDED` hoặc `RECORDING_FAILED`) + (`READY` hoặc `FAILED`).
- Chỉ khi LIVE mới lấy playback. URL trả về đã có token, được dùng nguyên vẹn; lấy lại trước `expires_at` tối đa 30 giây, thử lại sau 5 giây nếu lỗi/409. Trạng thái kết thúc không khởi tạo player replay. Nếu endpoint trả `mode: replay`, chỉ hiện thông báo giai đoạn 2.
- `ChatTokenOut` chưa có thời hạn token dùng một lần. Mỗi lần SDK gọi token provider đều POST token mới; không cache/reuse. `sessionExpirationTime` và `tokenExpirationTime` đều dùng `session_expires_at`: bản SDK hiện tại dùng `tokenExpirationTime` để hẹn kết nối lại, sớm 30–60 giây. Đây là mốc hẹn làm mới phiên, không phải suy luận thời hạn dùng lần đầu của token mã hóa. Reviewer nên xác nhận hợp đồng này cùng backend; nếu thêm thời hạn token riêng, cần đối chiếu cách SDK hẹn kết nối để tránh vòng lặp reconnect.
- Chat chỉ giữ 300 tin mới nhất trong phiên trình duyệt, không giả lập lịch sử. Tên lấy từ `sender.attributes.displayName`. Moderation chỉ hiện với giảng viên của lớp và capability tương ứng. Lý do mặc định: “Vi phạm nội quy lớp học”. Người bị ngắt kết nối bởi giảng viên không được tự động nối lại qua nút UI.
- Thông tin phát chỉ tải khi giảng viên mở panel “Phát trực tiếp”; đóng panel hủy request và bỏ dữ liệu khóa khỏi component. Stream key mặc định được che.
- `datetime-local` luôn được hiểu theo UTC+7, kể cả khi thiết bị ở múi giờ khác. Mọi thời gian hiển thị dùng `vi-VN`, `Asia/Ho_Chi_Minh`.
- Khi processing READY, lấy lại chi tiết phiên và tải transcript riêng; lỗi transcript không che tóm tắt/chương. Mốc thời gian là nội dung tham khảo, chưa seek video. Search/ask ngoài phạm vi các trang yêu cầu, chưa đưa vào UI.
- Chưa kiểm chứng đăng nhập/đăng ký/email thật, playback token với IVS thật, OBS, chat WebSocket/moderation thật, hoặc cấu hình CloudFront/MIME thực tế. Không có thay đổi AWS/backend, không commit.
- `npm audit` còn báo 9 mức moderate từ `uuid` của SDK chat và `minimatch` của typescript-eslint (không có high/critical sau cập nhật bộ test). Không ép nâng dependency xuyên major bằng override; cần theo dõi bản upstream. Router đã chọn nhánh 7 hỗ trợ React 18 để dùng bản vá hiện hành.

## Danh sách tệp được tạo

Các đường dẫn dưới đây tương đối với `frontend/`; không liệt kê `node_modules/`, `dist/` và kết quả kiểm thử sinh tự động.

```text
.env.development
.env.production
.gitignore
README.md
e2e/app.spec.ts
eslint.config.js
index.html
package-lock.json
package.json
playwright.config.ts
src/App.test.tsx
src/App.tsx
src/api/client.test.ts
src/api/client.ts
src/api/schema.d.ts
src/auth/AuthProvider.tsx
src/components/BroadcastPanel.tsx
src/components/ChatPanel.tsx
src/components/CopyField.tsx
src/components/Feedback.tsx
src/components/Layout.tsx
src/components/LivePlayer.tsx
src/components/StatusBadges.tsx
src/components/StudyMaterials.tsx
src/config.ts
src/hooks/useAuth.ts
src/hooks/useChatRoom.test.tsx
src/hooks/useChatRoom.ts
src/hooks/usePlayback.test.tsx
src/hooks/usePlayback.ts
src/hooks/useResource.ts
src/hooks/useSessionStatus.test.tsx
src/hooks/useSessionStatus.ts
src/lib/errors.ts
src/lib/format.ts
src/lib/session.test.ts
src/main.tsx
src/pages/AuthPages.tsx
src/pages/ClassPage.tsx
src/pages/ClassesPage.tsx
src/pages/NotFoundPage.tsx
src/pages/SessionPage.tsx
src/styles.css
tsconfig.json
vite.config.ts
```
