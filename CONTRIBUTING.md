# Quy ước làm việc

## Nhánh

- `main` luôn deploy được. Không push thẳng vào `main`.
- Mỗi việc trong sheet một nhánh, đặt tên theo mã việc: `s1.06-schema-rds`, `s2.05-reconciler`.

## Commit

- Mỗi người tự commit phần mình làm, bằng tài khoản GitHub của mình.
- Message ngắn, bắt đầu bằng mã việc: `S1.06: thêm migration bảng session`.

## Pull request

- Mở PR vào `main`, tiêu đề có mã việc.
- Mô tả: làm gì, đã thử thế nào, đáp ứng tiêu chí nghiệm thu nào trong sheet.
- Cần ít nhất 1 người duyệt. Lead duyệt các PR đụng tới `infra/` và `pipeline/`.
- Sau khi merge, cập nhật cột Trạng thái trong sheet.

## Bí mật

- Không commit khóa AWS, API key, private key ký token, file `.env` hay thư mục `cdk.out/`.
- Bí mật dùng chung để trong Secrets Manager.

## Dùng AI agent

- Ai dùng Claude Code, Codex, Cursor… thì bảo agent đọc `AGENTS.md` trước khi làm. Người dùng agent chịu trách nhiệm cho mọi lệnh agent chạy, nhất là lệnh AWS.
