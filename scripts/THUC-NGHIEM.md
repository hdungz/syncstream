# Chạy thực nghiệm E1–E3, k6 và bảng chấm NFR-18

Hướng dẫn chạy các script trong `scripts/` theo SRS mục 8.1 (S3.03–S3.08). Mọi lệnh chạy từ gốc repo, dùng profile
`hdung` (đổi bằng `AWS_PROFILE`), stage `dev` (đổi bằng `SYNCSTREAM_STAGE`). Kết quả nằm trong `scripts/out/`
(đã gitignore, có id buổi và tài khoản thử).

## 0. Chuẩn bị

```bash
AWS_PROFILE=hdung ./scripts/aws-resume.sh                       # bật môi trường, 5–10 phút
uv run --with "boto3[crt]" --with websockets python scripts/e2e_dev.py setup   # 3 tài khoản thử
```

E1 và E2(a), E2(b) cần rule nhận sự kiện giả lập `syncstream.test`. Có hai cách, Lead chọn một:

| Cách | Lệnh | Ghi chú |
|---|---|---|
| Bật tạm trên dev | `cd infra && SYNCSTREAM_E1_TEST_EVENTS=1 npx aws-cdk@2.1147.0 diff SyncStream-dev-Pipeline` rồi `deploy` khi Lead duyệt | Nhanh, rẻ. Lệch SRS 8.1 ("rule chỉ bật ở môi trường test"), ghi rõ trong báo cáo. Deploy lại không có biến này thì rule bị gỡ |
| Stage `test` riêng | `SYNCSTREAM_STAGE=test npx aws-cdk@2.1147.0 deploy --all` | Đúng SRS, nhưng dựng thêm VPC, NAT, RDS, ALB, CloudFront (khoảng 30 phút, khoảng 2 USD/ngày). Cần chép bản ghi nguồn sang bucket test: `prepare --source-bucket syncstream-recordings-505464394550` |

## 1. E1: burst 20 bản ghi (NFR-04, NFR-06)

```bash
S="uv run --with "boto3[crt]" python scripts/e1_burst.py"
$S prepare            # một lần: cắt bản ghi dài nhất thành 20 bản HLS 10 phút ở test-recordings/e1/
$S run                # seed 20 buổi, gửi 20 sự kiện trong 5 phút, chờ xong, in báo cáo
$S run                # lượt 2 (SRS: lặp 2 lần)
$S cleanup --run <mã lượt>   # sau khi đã chụp dashboard và lưu báo cáo
```

Báo cáo: `scripts/out/e1-<lượt>-report.md`, có thời gian từng bước, p50 và p95, retry, throttle, số task ffmpeg
đồng thời, thời gian chờ task, chi phí ước tính. Trong lúc chạy, chụp dashboard CloudWatch `syncstream-dev`.

NFR-05 (3 buổi phát thật): mở 3 cửa sổ ẩn danh bằng 3 tài khoản giáo viên, phát OBS cùng lúc khoảng 10 phút,
hoặc chạy `e2e_dev.py stream` ở 3 terminal với 3 buổi khác nhau.

## 2. E2: phục hồi lỗi (NFR-08, NFR-09, NFR-10)

```bash
S="uv run --with "boto3[crt]" python scripts/e2_faults.py"
# (a) ffmpeg nhận file hỏng
$S inject --kind broken && $S wait          # FAILED ở EXTRACT_AUDIO, có failed_step trong RDS
$S fix-hls && $S redrive                     # sửa nguyên nhân, Redrive, tới READY
# (a) âm thanh im lặng: xem bước nào báo lỗi
$S inject --kind silent && $S wait
# (a) LLM sai: deploy Pipeline với SYNCSTREAM_LLM_MODEL=<id sai>, inject --kind good, wait,
#     deploy lại model đúng, redrive (mỗi lần deploy cần Lead duyệt diff)
# (b) sự kiện trùng
$S inject --kind good && $S wait && $S dup --times 3   # đếm execution, job Transcribe, đoạn, chương trước/sau
# (c) thiếu sự kiện IVS: tắt rule thật, phát 2 phút, chờ reconciler (≤ 20 phút); script luôn bật lại rule
$S rule-off
$S cleanup
```

E2(d) (kill task API khi đang tải): chạy cùng k6, xem mục 4.

## 3. E3: bảo mật (NFR-12, NFR-13, NFR-14)

```bash
uv run --with "boto3[crt]" python scripts/e3_security.py all   # live (khoảng 13 phút), replay, iam, network
```

Kết quả: `scripts/out/e3-results.json`, ma trận IAM ở `scripts/out/e3-iam-matrix.json`.

## 4. NFR-07: k6 200 người dùng ảo (và E2(d))

```bash
uv run --with "boto3[crt]" python scripts/k6_run.py run --vus 200 --users 10 --kill-at 150
uv run --with "boto3[crt]" python scripts/k6_run.py cleanup
```

k6 chạy bằng Docker (`grafana/k6`). Kết quả: `scripts/out/k6-summary.json`, `k6-report.json` (p95, tỉ lệ lỗi, số task
API theo thời gian, metric ALB và ECS). Muốn số đo NFR-07 sạch thì chạy một lần không có `--kill-at`.

## 5. NFR-18: bảng chấm

```bash
uv run --with "boto3[crt]" python scripts/nfr18_kit.py --count 5
```

Hai người chấm điền `scripts/out/nfr18/bang-cham.md` và `cau-hoi.csv` (20 câu có đáp án, 5 câu ngoài bài, hỏi trợ
giảng trên web).

## 6. Dọn và tắt

```bash
uv run --with "boto3[crt]" --with websockets python scripts/e2e_dev.py cleanup   # xóa tài khoản thử
AWS_PROFILE=hdung ./scripts/aws-pause.sh
```

Nếu đã bật rule E1 trên dev: deploy lại Pipeline không có `SYNCSTREAM_E1_TEST_EVENTS` để gỡ rule.
