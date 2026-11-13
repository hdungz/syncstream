# SyncStream web

React 18 + Vite + TypeScript strict. Giao diện tiếng Việt cho giáo viên và sinh viên, giữ nguyên các route và hợp đồng API tại `/api`.

## Chạy cục bộ

Yêu cầu Node.js >= 22.12 và npm.

```sh
cd frontend
npm ci
npm run dev:mock
```

Mở `http://localhost:5173` (hoặc cổng Vite in trên terminal). Mock chỉ hoạt động khi `import.meta.env.DEV && import.meta.env.VITE_MOCK === "1"`. Mọi điểm sử dụng đều tải động `src/mock/fixtures.ts`; production loại bỏ các nhánh này, kể cả khi build với `VITE_MOCK=1`.

Mock bỏ qua cấu hình/đăng nhập Amplify và Cognito, trả tất cả API mà giao diện dùng từ bộ nhớ, không fetch backend và không mở IVS Chat WebSocket. Có ba lớp, buổi SCHEDULED, LIVE, ENDED + RECORDED + PROCESSING và READY; READY có tóm tắt, chương và bản ghi lời. Tạo lớp và buổi học cập nhật bộ nhớ; tải lại trang đặt lại dữ liệu. Mã tham gia hợp lệ: `CLOUD6`, `WEB202`, `DATA26`.

Người dùng mặc định là giáo viên. Chọn vai trò ở phần tài khoản trên app bar; vai trò lưu trong sessionStorage và việc đổi vai trò tải lại trang hiện tại. Có thể mở trực tiếp với `?role=teacher` hoặc `?role=student`. Trang `/login` luôn xem được trong mock; nhập email hợp lệ và mật khẩu bất kỳ để vào ứng dụng. Đăng ký/xác nhận/gửi lại mã cũng chỉ chạy cục bộ.

| Màn hình             | Đường dẫn                     |
| -------------------- | ----------------------------- |
| Đăng nhập            | `/login`                      |
| Bảng điều khiển      | `/`                           |
| Lịch chung           | `/calendar`                   |
| Trang chủ lớp        | `/classes/cloud`              |
| Buổi học của lớp     | `/classes/cloud/sessions`     |
| Lịch của lớp         | `/classes/cloud/calendar`     |
| Trực tiếp, giáo viên | `/sessions/live?role=teacher` |
| Trực tiếp, sinh viên | `/sessions/live?role=student` |
| Nội dung READY       | `/sessions/ready`             |
| Chờ bắt đầu          | `/sessions/scheduled`         |
| Đang xử lý           | `/sessions/processing`        |

Chat có ba tin nhắn ban đầu, gửi tin nhắn hiển thị ngay tại chỗ, kiểm duyệt hoạt động trong bộ nhớ. Mock dùng HLS công khai `https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8` để thử IVS Player. Nếu trình duyệt/SDK không phát được, vùng video đen hiển thị thông báo thay thế và nút thử lại; không giả lập video bài giảng. Đồng hồ LIVE tính từ `scheduled_at` vì API chưa cung cấp thời gian bắt đầu phát thực tế; tooltip nêu rõ điều này.

## Thiết kế

Tham khảo các mẫu tương tác, không dùng logo, tên hay nhận diện của sản phẩm tham khảo:

- **Kiểu trang khóa học (13/11/2026, tham khảo mapstudy.edu.vn/khoa-hoc):** nền trắng, xanh chính `#155e94`, ô và chip nền `#f0f3f7` bo 12px. Header dính trên cùng: logo, ô "Tìm lớp học" (lọc ngay danh sách lớp qua `?q=`, không phân biệt dấu), menu chữ Lớp học và Lịch học, tài khoản. Đầu mỗi trang có đường dẫn (nút nhà, mũi tên). Trang Lớp học: cột trái "Lớp của tôi" (ô bấm đổi nền xanh khi rê chuột), bên phải tiêu đề in hoa, chip lọc (Tất cả, Đang phát, Sắp có buổi, Có bản ghi) và lưới thẻ có bìa vuông màu theo lớp. Trang lớp: cột trái "Mục của lớp" (Trang chủ, Buổi học, Lịch) và mã lớp; trang chủ lớp có buổi đang phát, bản ghi mới nhất và học phần theo tuần. Không dùng dấu "·" ngăn cách, chấm trạng thái hay ký tự Unicode làm icon; icon vẽ bằng SVG trong `components/Icon.tsx`.

- **Google Classroom / Microsoft Teams for Education:** app bar 56 px, tên sản phẩm và breadcrumb, tài khoản; lưới thẻ lớp khoảng 300 px với dải màu đặc theo hash id (sáu màu trầm). Thẻ hiển thị buổi LIVE, buổi sắp tới hoặc buổi gần nhất, trạng thái và mã lớp chỉ dành cho giáo viên. Tạo/tham gia lớp mở hộp thoại nhỏ.
- **Canvas / Teams:** tiêu đề lớp và mã tham gia, tab “Buổi học”, danh sách dày vừa phải gồm thời gian, tiêu đề, ba trạng thái độc lập, nút vào phòng/xem lại. Tạo buổi học qua hộp thoại.
- **Twitch / YouTube Live:** video 16:9 trên nền đen, nhãn đỏ TRỰC TIẾP và đồng hồ; thông tin buổi học và panel OBS thu gọn ở dưới. Chat bên phải rộng 340 px, cao bằng viewport dưới app bar, danh sách cuộn riêng và ô nhập cố định cuối cột. Mobile xếp video, thông tin, chat theo chiều dọc.
- **Khan Academy / Coursera:** READY dùng mục lục chương ở sidebar trái, chương đang chọn được đánh dấu và cuộn tới phần bản ghi lời tương ứng. Cột chính có vùng xem lại giai đoạn 2, tóm tắt và bản ghi lời theo thời gian. Chưa seek video. Chat và thiết lập OBS của giáo viên vẫn có thể mở bên dưới nội dung READY.
- **Google sign-in:** thẻ auth giữa trang khoảng 400 px, nền xám nhạt, nhãn rõ ràng, nút chính toàn chiều rộng, liên kết bên dưới.

Token trong `src/styles.css`:

| Token                        | Giá trị                     |
| ---------------------------- | --------------------------- |
| `--background` / `--surface` | `#f6f7f9` / `#fff`          |
| `--text` / `--muted`         | `#1f2328` / `#5b6570`       |
| `--border`                   | `#e3e6ea`                   |
| `--primary` / `--focus`      | `#1f6feb`                   |
| `--danger`                   | `#b4232c`                   |
| `--success` / `--amber`      | `#25643c` / `#82540b`       |
| Radius                       | 8 px thẻ/ô nhập, 6 px nút   |
| Shadow                       | `0 1px 2px rgba(0,0,0,.06)` |

Be Vietnam Pro được phục vụ cục bộ qua `@fontsource`, body 14 px/1.5, tiêu đề trang 22–24 px/600, tiêu đề phần 16 px/600; spacing theo bước 4/8 px. Không gradient, hero hay nội dung quảng bá. Các nút có trạng thái focus/disabled và biến thể primary, secondary, ghost, danger. Trạng thái dùng chấm màu và nhãn tiếng Việt.

Landmark, label, skip link, focus ring, aria-live cho chat/trạng thái được giữ. Hộp thoại dùng `<dialog>.showModal()` để trình duyệt giữ focus bên trong và làm phần nền inert; Esc đóng và trả focus về nút mở. Nút kiểm duyệt xuất hiện khi hover/focus-within và luôn hiển thị trên mobile. Màu trạng thái có nền nhạt và chữ đủ đậm; trạng thái không chỉ truyền bằng màu.

## Kiểm tra

```sh
npm run build
npx tsc --noEmit
npm run lint
npm test
npm run test:e2e
```

Vitest kiểm tra điều hướng/quyền lớp, đăng ký/xác nhận, READY/replay, hợp đồng fetch, lỗi HTTP, polling khi ẩn/hiện tab, làm mới playback và vòng đời/quyền chat. Các test hiện có chỉ đổi assertion khi markup/nhãn thay đổi. Bộ test mock bổ sung xác nhận tạo lớp, gửi/xóa chat, khóa phát và chọn chương mà không gọi fetch, Cognito hay IVS Chat. Playwright chặn request ngoài localhost và giả lập ranh giới auth/chat, dùng API wrapper thật, kiểm tra mobile 375 px, dialog, khóa phát và kiểm duyệt. Nếu thiếu Chromium:

```sh
npx playwright install chromium
# Hoặc dùng Chrome đã cài:
PLAYWRIGHT_CHROME_PATH='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm run test:e2e
```

Trong môi trường thực hiện tác vụ, Chromium của Playwright chưa được cài; thử Chrome đã cài cũng dừng ở bước launch với SIGABRT. Vì vậy chưa xác nhận e2e hay kiểm tra hình ảnh trên trình duyệt tại đây.

Kiểm tra fixture không lọt production (grep trả mã 1 là không có kết quả):

```sh
npm run build
grep -R -l -E 'SYNCSTREAM_MOCK_FIXTURE_ONLY|preview@example.edu.vn|test-streams.mux.dev' dist/
```

## Chế độ thật và hợp đồng được giữ

```sh
npm run dev
```

Chế độ thật dùng Cognito SRP với Amplify v6, email + name khi đăng ký, quyền từ `cognito:groups` trong access token. Quyền giáo viên trong lớp còn yêu cầu `ClassOut.my_role === "teacher"`. Backend quyết định quyền truy cập. Mock switch không tồn tại trong production.

`.env.development` và `.env.production` chứa các định danh công khai `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`, `VITE_AWS_REGION`. Không đặt bí mật trong `VITE_*`. Dev proxy `/api` dùng `VITE_DEV_API_PROXY` (mặc định endpoint đã cấu hình trong `vite.config.ts`); có thể ghi đè trong `.env.local`:

```dotenv
VITE_DEV_API_PROXY=http://localhost:8000
```

`src/api/schema.d.ts` được sinh từ hợp đồng backend; `npm run gen:api` sinh lại khi cần. Wrapper gửi Cognito access token, xử lý 401 về login và giữ đường dẫn đang mở, chuyển lỗi HTTP sang tiếng Việt. Lớp được tìm trong danh sách `/api/classes` vì chưa có API chi tiết lớp riêng.

Ba trạng thái session/recording/processing được giữ độc lập. Poll `/status` sau mỗi response 3 giây, dừng khi tab ẩn và chạy ngay khi hiện; kết thúc khi ENDED + (RECORDED hoặc RECORDING_FAILED) + (READY hoặc FAILED). Playback chỉ tải khi LIVE, giữ nguyên URL có token, làm mới trước expiry; replay chưa khởi tạo video. API/OBS thật chưa được gọi để kiểm thử tác vụ này.

Chat thật vẫn dùng IVS Chat SDK, lấy token mới mỗi lần token provider được gọi, giữ tối đa 300 tin trong phiên, tên từ `sender.attributes.displayName`; tag giáo viên dùng `sender.attributes.role === "teacher"` nếu backend cung cấp. Kiểm duyệt cần quyền giáo viên của lớp và capability từ token. Người bị giáo viên ngắt kết nối không được tự nối lại. `session_expires_at` dùng làm mốc hẹn làm mới phiên đến khi API có expiry token riêng.

Panel OBS chỉ tải thông tin khi mở; đóng panel hủy request và bỏ khóa khỏi component. Khóa mặc định được che. Thời gian nhập/hiển thị dùng Việt Nam UTC+7. READY tải lại session và transcript riêng; lỗi transcript không che phần tóm tắt/chương.

## IVS assets và hosting

`ivsAssets()` trong `vite.config.ts` phục vụ hai asset cục bộ từ package `amazon-ivs-player`: `/ivs/amazon-ivs-wasmworker.min.js` và `/ivs/amazonivsplayer.wasm`. Production ghi vào `dist/ivs/`. Player được tải động, hủy khi rời trang, tự phát ở chế độ tắt tiếng. Hosting phải trả WASM với MIME `application/wasm`, worker với MIME JavaScript và hỗ trợ SPA fallback cho các route giao diện. Không rewrite `/api/*` hay `/ivs/*` sang `index.html`.

Tác vụ chỉ thay đổi `frontend/`, không triển khai, gọi AWS hay commit.
