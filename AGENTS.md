# Quy tắc cho AI agent làm việc trong repo SyncStream

File này dành cho mọi agent viết code hoặc chạy lệnh trong repo (Claude Code, Codex, Cursor, Copilot…). Người dùng agent phải bảo agent đọc file này trước khi làm. Quy tắc ở đây **ưu tiên hơn** thói quen mặc định của agent.

Nguyên tắc chung: **làm đúng việc được giao, kiểm tra trước khi báo xong, không đụng vào thứ tốn tiền hay khó hoàn tác khi chưa có người đồng ý.** Không chắc thì dừng lại và hỏi, đừng đoán.

## 0. Đọc tài liệu trước khi làm (bắt buộc)

Trước khi sửa code, viết hạ tầng hay chạy lệnh AWS, agent **phải đọc hết** hai file:

1. [`docs/SyncStream — Đặc tả yêu cầu phần mềm (SRS).md`](docs/SyncStream%20—%20Đặc%20tả%20yêu%20cầu%20phần%20mềm%20(SRS).md): yêu cầu FR/NFR, luồng nghiệp vụ, **hợp đồng dữ liệu** (mục 6: trạng thái buổi, sự kiện IVS, execution, cấu trúc S3, JSON, danh sách API), thực nghiệm E1–E3, CHANGELOG.
2. [`docs/SyncStream — Kiến trúc cloud trên AWS.md`](docs/SyncStream%20—%20Kiến%20trúc%20cloud%20trên%20AWS.md): kiến trúc, state machine, quyết định kiến trúc, mạng và IAM, chịu lỗi, reconciler, chi phí, ai sở hữu phần nào.

Quy tắc khi dùng hai file này:

- Đây là **nguồn sự thật** cho thiết kế. Code phải khớp với chúng; việc được giao mà trái với tài liệu thì **dừng lại và hỏi Lead**, không tự chọn một bên.
- Khi trả lời hay lập kế hoạch, dẫn đúng mục (ví dụ "SRS 6.1", "Kiến trúc 7.2") để người dùng kiểm được.
- **Không tự sửa** hai file md này. Bản gốc là Claude Doc của Lead (link trong `README.md`); file md là bản xuất ra để agent đọc. Thấy tài liệu sai hoặc thiếu thì ghi lại và báo Lead.
- File dài: đọc mục lục (`grep -n "^#"`) rồi đọc trọn các mục liên quan tới việc đang làm, ít nhất là mục 6 của SRS khi đụng tới API, schema, trạng thái hay pipeline.
- Đọc thêm `docs/tong-quan-da-lam.md` để biết cái gì **đã làm và đã deploy**, tránh làm lại.

## 1. Bối cảnh bắt buộc phải biết

- AWS: tài khoản `505464394550`, region `ap-south-1`. Mỗi người dùng IAM user riêng (profile của mình), **không bao giờ dùng root**.
- Hạ tầng viết bằng **AWS CDK Python** trong `infra/` (5 stack: Network, Data, Auth, App, Pipeline). **Không dùng Terraform**, không tạo tài nguyên bằng tay trên Console hay bằng `aws ... create-*`.
- Tài liệu: SRS và Kiến trúc trong `docs/` (mục 0); việc của từng người trong sheet kế hoạch (link trong `README.md`).
- Ngân sách cả đồ án dưới 150 USD. Mỗi giờ quên tắt máy là tiền thật.

## 2. Thao tác AWS qua AWS MCP (bắt buộc)

Mọi việc với AWS (xem tài nguyên, đọc log, gọi API, tra tài liệu) agent làm qua **AWS MCP Server**, không gõ `aws ...` trong terminal. MCP chạy bằng IAM user của chính bạn, có ghi log, và kèm tài liệu AWS mới nhất nên agent ít đoán sai hơn.

1. **Cài trước khi làm việc với AWS** (cần `uv`: `brew install uv`). Thay `<profile>` bằng profile CLI của bạn, rồi khởi động lại agent.
   - Claude Code:
     ```bash
     claude mcp add aws-mcp -s user -e AWS_MCP_PROXY_PROFILES=<profile> -- uvx mcp-proxy-for-aws@latest https://aws-mcp.us-east-1.api.aws/mcp
     ```
   - Codex (`~/.codex/config.toml`):
     ```toml
     [mcp_servers.aws-mcp]
     command = "uvx"
     args = ["mcp-proxy-for-aws@latest", "https://aws-mcp.us-east-1.api.aws/mcp"]
     env = { AWS_MCP_PROXY_PROFILES = "<profile>" }
     ```
   - Cursor và agent khác đọc file JSON (`.cursor/mcp.json`…):
     ```json
     { "mcpServers": { "aws-mcp": { "command": "uvx",
       "args": ["mcp-proxy-for-aws@latest", "https://aws-mcp.us-east-1.api.aws/mcp"],
       "env": { "AWS_MCP_PROXY_PROFILES": "<profile>" } } } }
     ```
2. **Kiểm kết nối đầu mỗi phiên:** gọi `aws___run_script` chạy `sts GetCallerIdentity`. Kết quả phải là tài khoản `505464394550` và IAM user của bạn. Sai tài khoản, ra root, hoặc lỗi thì **dừng lại**, không làm tiếp.
3. **Luôn truyền `region_name="ap-south-1"`** khi gọi API trong `aws___run_script`. Địa chỉ MCP có chữ `us-east-1` nhưng tài nguyên của dự án nằm ở `ap-south-1`; quên region là "không thấy gì" rồi kết luận sai.
4. Viết code hay hạ tầng đụng tới dịch vụ AWS: tra trước bằng `aws___search_documentation` (và `aws___retrieve_skill` nếu có skill hợp), đừng dựa vào trí nhớ.
5. Ngoại lệ được chạy trong terminal, vì công cụ cần credential trên máy: `npx aws-cdk ... synth/diff/deploy`, `scripts/aws-pause.sh`, `scripts/aws-resume.sh`, `scripts/e2e_dev.py`, `aws login`. Ngoài các lệnh này không gọi `aws` CLI.
6. MCP lỗi (thường do phiên đăng nhập hết hạn, khoảng nửa ngày một lần): nhờ người dùng chạy `aws login --profile <profile>` rồi kết nối lại MCP (Claude Code: `/mcp`). **Không tự chuyển sang `aws` CLI** khi chưa được người dùng đồng ý.
7. MCP không nới quy tắc nào: tạo hay sửa tài nguyên vẫn qua CDK (mục 4), thao tác tốn tiền hay khó hoàn tác vẫn phải hỏi trước (mục 3), vẫn không đọc giá trị secret (mục 5). Đọc và kiểm thì cứ làm; ghi, xóa, dừng, khởi động thì hỏi.

## 3. Tiền và tài nguyên AWS (quan trọng nhất)

1. **Hết phiên làm việc phải tắt môi trường**, trừ khi người dùng nói rõ là để chạy tiếp:
   ```bash
   AWS_PROFILE=<profile> ./scripts/aws-pause.sh
   ```
   Bật lại khi cần: `AWS_PROFILE=<profile> ./scripts/aws-resume.sh` (5–10 phút).
2. Trước khi kết thúc, báo cho người dùng thứ gì **đang chạy và tốn tiền**: số task ECS, trạng thái RDS, NAT, task Fargate chạy tay, kênh IVS đang phát.
3. Task Fargate, job Transcribe, kênh IVS tạo ra để thử: **dọn ngay sau khi thử xong** và nói đã dọn gì. Dữ liệu thử (tài khoản Cognito thử, buổi học thử) cũng dọn, ví dụ `scripts/e2e_dev.py cleanup`.
4. Không tạo NAT Gateway, RDS Multi-AZ, instance lớn hơn `t4g.small`, hay dịch vụ mới chưa có trong tài liệu kiến trúc. Cần thì hỏi Lead.
5. Không chạy vòng lặp gọi API AWS hàng loạt (tạo 20 kênh IVS, 20 job Transcribe…) khi chưa được duyệt. `CreateChannel` giới hạn 5 lần/giây.

## 4. Deploy và thay đổi hạ tầng

1. Mọi thay đổi hạ tầng đi qua CDK: sửa code trong `infra/` → `cdk diff` → **đưa diff cho người dùng xem** → chỉ `cdk deploy` khi người dùng đồng ý rõ ràng.
   ```bash
   cd infra && npx aws-cdk@2.1147.0 diff <Stack> --profile <profile>
   ```
2. Diff có chữ `replace`, `destroy` hoặc đụng `Network`, `Data` (VPC, RDS, bucket ghi hình, khóa ký token): **dừng lại, báo Lead**, không tự deploy.
3. **Không bao giờ** chạy `cdk destroy`, xóa stack, xóa bucket, xóa RDS hay xóa snapshot trên môi trường dev.
4. Không sửa tài nguyên trực tiếp trên Console để "chữa cháy". Nếu buộc phải làm, ghi lại và sửa CDK cho khớp ngay sau đó.
5. Không đụng vào AWS Organizations, IAM user của người khác, billing, quota.

## 5. Bí mật

1. Không đọc giá trị secret (`secretsmanager get-secret-value`), không in API key, mật khẩu, private key, stream key ra màn hình hay vào log.
2. Không commit `.env`, file `.pem`, `scripts/.e2e-state.json`, token hay bất kỳ khóa nào. Kiểm `git diff --staged` trước khi commit.
3. Bí mật mới để trong Secrets Manager, khai báo bằng CDK; code đọc qua biến môi trường trỏ tới ARN của secret.
4. Agent không tự nhập mật khẩu hay đăng nhập thay người dùng. Cần đăng nhập AWS thì nhờ người dùng chạy `aws login --profile <profile>`.

## 6. Git và GitHub

1. Không push thẳng vào `main`, không force push, không merge PR của người khác. Mỗi việc một nhánh theo `CONTRIBUTING.md` (ví dụ `s2.05-reconciler`).
2. Commit message tiếng Việt, bắt đầu bằng mã việc: `S2.05: reconciler tự kết thúc buổi sau 30 phút`.
3. **Không thêm dòng `Co-Authored-By: <AI>` hay "Generated with …"** vào commit hoặc mô tả PR. Commit đứng tên người làm.
4. Chỉ commit khi người dùng bảo. Commit chỉ những file thuộc việc đang làm; không gộp file lạ (`CLAUDE.md`, file nháp, `node_modules`, `.uv-cache`).

## 7. Code

1. Làm đúng phạm vi việc được giao. Thấy lỗi ở chỗ khác thì **báo**, không tự sửa lan sang.
2. Không đổi hợp đồng dùng chung khi chưa có Lead duyệt: API (`backend/app/models.py`, `backend/openapi.json`), schema RDS, ba cột trạng thái (SRS 6.1), cấu trúc S3 (SRS 6.4), JSON bản ghi lời và tóm tắt (SRS 6.5).
3. Đổi schema: **thêm migration mới** trong `backend/alembic/versions/`, không sửa migration đã có.
4. Câu `FINALIZE_RECORDING_SQL` và hàm `pipeline_input` (input execution) có hai bản giống hệt (`backend/app/db/repo.py` và `pipeline/lambdas/dispatcher/handler.py`). Sửa một bên thì sửa cả bên kia.
5. Đổi API thì sinh lại spec và kiểu cho web:
   ```bash
   cd backend && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2))" > openapi.json
   ```
   ```bash
   cd frontend && npm run gen:api
   ```
6. Giao diện tiếng Việt, theo phong cách đã có (`frontend/README.md`); xem thử không cần AWS bằng `npm run dev:mock`.

## 8. Kiểm tra trước khi báo "xong"

Chạy đúng phần mình sửa và **dán kết quả thật** (số test đạt/trượt). Không có kết quả thì không được nói "đã test".

| Phần | Lệnh |
|---|---|
| Backend | `cd backend && uv run pytest -q` (cần Docker) |
| Dispatcher | `uv run --python 3.12 --with pytest --with "psycopg[binary]" --with boto3 pytest -q -p no:cacheprovider pipeline/lambdas/dispatcher/tests` (cần Docker) |
| Web | `cd frontend && npx tsc --noEmit && npm run lint && npm test && npm run build` |
| Hạ tầng | `cd infra && npx aws-cdk@2.1147.0 synth` rồi `diff` (mục 4) |
| Trên AWS thật | `scripts/e2e_dev.py` (xem đầu file), nhớ bước `cleanup` |

Test trượt thì báo nguyên văn lỗi; không sửa test cho "qua" khi chưa hiểu vì sao trượt. Không tắt test, không thêm `skip`.

## 9. Những điều đã biết, đừng làm lại sai

- OBS phát vào kênh BASIC tối đa 3,5 Mbps: dùng 720p, 30 fps, CBR khoảng 2.500 kbps. Vượt mức là IVS ngắt luồng.
- Buổi học chỉ kết thúc khi giáo viên bấm (`POST /api/sessions/{id}/end`); OBS rớt mạng không kết thúc buổi.
- Sự kiện IVS đến chậm 5–15 giây và có thể trùng, sai thứ tự; mọi cập nhật trạng thái phải có điều kiện.
- Redrive chỉ được trong 14 ngày và dùng định nghĩa state machine cũ.
- Log chat IVS ghi vào CloudWatch Logs, không ghi S3.

## 10. Kết thúc mỗi phiên, agent báo cho người dùng

1. Đã sửa file nào, vì sao.
2. Đã chạy kiểm tra nào, kết quả thật.
3. Cái gì chưa làm hoặc chưa kiểm được.
4. Tài nguyên AWS đã tạo hay đã dọn; môi trường đang **bật hay đã tắt**.
5. Đã commit/push chưa, ở nhánh nào.
