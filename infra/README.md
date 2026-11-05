# SyncStream infra (AWS CDK, Python)

Hạ tầng tĩnh của SyncStream viết bằng AWS CDK, triển khai qua CloudFormation. Tài nguyên theo buổi học (kênh IVS, phòng chat) do backend tạo, không nằm ở đây.

- Tài khoản `505464394550`, region `ap-south-1` (cấu hình trong `syncstream_infra/config.py`)
- Mọi tài nguyên có tag `project=syncstream` và `stage=dev`
- Tài khoản đã bootstrap CDK (stack `CDKToolkit`)

## Cần có

- [uv](https://docs.astral.sh/uv/), Node.js (để chạy `npx aws-cdk`)
- Profile AWS CLI của chính mình, đăng nhập bằng IAM user (không dùng root):

```bash
aws login --profile <tên> --region ap-south-1
```

## Lệnh thường dùng

```bash
cd infra
npx aws-cdk@2.1147.0 synth --profile <tên>              # sinh template, không đụng AWS
npx aws-cdk@2.1147.0 diff --profile <tên>               # xem sẽ thay đổi gì
npx aws-cdk@2.1147.0 deploy <Stack> --profile <tên>     # triển khai một stack
```

Luôn chạy `diff` trước `deploy`. Thay đổi trong `infra/` đi qua PR và Lead duyệt.

## Stack

| Stack | Nội dung | Trạng thái |
|---|---|---|
| `SyncStream-dev-Network` | VPC 10.20.0.0/16 trên 2 AZ (subnet public, app, db), NAT instance t4g.micro có auto recovery, S3 gateway endpoint, `AppSg` dùng chung | Đã deploy |
| `SyncStream-dev-Data` | RDS PostgreSQL 17 db.t4g.micro, secret `syncstream/dev/db`, bucket `syncstream-recordings-505464394550`, IVS recording configuration | Đã deploy |
| `SyncStream-dev-Auth` | Cognito user pool `syncstream-dev`, nhóm `teacher`/`student`, app client `syncstream-web` | Đã deploy |
| `SyncStream-dev-App` | ECS cluster `syncstream-dev`, service `syncstream-api` (Fargate ARM64), ALB nội bộ, CloudFront với VPC origin | Đã deploy |
| `SyncStream-dev-Pipeline` | EventBridge, Step Functions, Lambda, ffmpeg | Giai đoạn 2 |

Giá trị cần dùng (cũng có ở tab Outputs của từng stack trong CloudFormation):

| Mục | Giá trị |
|---|---|
| API qua CloudFront | `https://dq0e5fo2btoub.cloudfront.net` (tài liệu: `/api/docs`) |
| Cognito user pool | `ap-south-1_ptfzU8wIL` |
| Cognito web client | `cbe4tg153g8dhckl2fssq238p` |
| RDS endpoint | `syncstream-dev-data-db5d02a0a9-dlgxy71acasb.c30u28qqk0zg.ap-south-1.rds.amazonaws.com` (chỉ vào được từ trong VPC) |
| Secret DB | `syncstream/dev/db` |
| Bucket ghi hình | `syncstream-recordings-505464394550` |
| IVS recording configuration | `arn:aws:ivs:ap-south-1:505464394550:recording-configuration/cnwVJrcDBLKh` |

## Lưu ý

- API đang chạy 1 task vì còn dùng dữ liệu mẫu trong bộ nhớ. Nối RDS xong (S1.06) thì nâng `max_capacity` lên 3 trong `app_stack.py`.
- Bucket ghi hình chưa có lệnh Deny trên `ivs/*`: thêm sau khi ghi hình thử thành công (SRS mục 9, điểm 13).
- Xóa stack `Data` thì RDS để lại snapshot và bucket ghi hình được giữ lại (RETAIN), không mất dữ liệu.
- Sửa code API trong `backend/` rồi `deploy SyncStream-dev-App` là CDK tự build image ARM64 (cần Docker đang chạy) và cập nhật service.
- Chi phí khi để chạy cả ngày: khoảng 1,5 USD (RDS, ALB, NAT, IPv4, 1 task Fargate).
