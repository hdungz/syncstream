# Pipeline hậu kỳ (S2.01–S2.05)

Code của 4 bước, state machine và các Lambda đồng bộ trạng thái. **Chưa có hạ tầng**: S2.06 (Cloud Infra)
dựng bằng CDK trong `infra/syncstream_infra/pipeline.py` theo bảng dưới. Thiết kế: Kiến trúc mục 3, 5.3,
7.2; hợp đồng: SRS 6.1–6.5.

```
dispatcher / API / reconciler ──StartExecution ss-{session_id}──▶ pipeline.asl.json
  EXTRACT_AUDIO ─▶ extract-audio.asl.json (child: Fargate ffmpeg, đọc ExitCode)
  TRANSCRIBE ⇄ TRANSCRIBE_CHECK ⇄ TRANSCRIBE_WAIT 30s   (Lambda transcribe_step)
  SUMMARIZE                                             (Lambda summarize)
  PUBLISH                                               (Lambda dispatcher/publish.py)
Step Functions Execution Status Change ─▶ status_sync ─▶ RDS
EventBridge Scheduler 10 phút ─▶ reconciler ─▶ RDS (+ S3, IVS, Step Functions)
```

## Input execution (SRS 6.3, thêm `recording_prefixes`)

```json
{"language":"vi-VN","recording_prefix":"ivs/v1/…/rec1/","recording_prefixes":["ivs/v1/…/rec1/","ivs/v1/…/rec2/"],"session_id":"…"}
```

`recording_prefixes` là mọi mảnh `ENDED` theo thứ tự ghi; ffmpeg nối âm thanh các mảnh. Chuỗi JSON được
tạo ở **hai chỗ phải giống hệt** (khóa sắp xếp, không khoảng trắng) để StartExecution lặp lại không báo
`ExecutionAlreadyExists`: `pipeline_input` trong `lambdas/dispatcher/handler.py` và `backend/app/db/repo.py`.

## Bàn giao cho S2.06

| Thành phần | Mã | Entry point | Mạng | Biến môi trường | Quyền (Kiến trúc 5.3) |
|---|---|---|---|---|---|
| State machine cha | `statemachine/pipeline.asl.json` | | | thay `${ExtractAudioStateMachineArn}`, `${TranscribeStepFunctionArn}`, `${SummarizeFunctionArn}`, `${PublishFunctionArn}` | `states:StartExecution` child; `DescribeExecution`, `StopExecution` execution của child; `events:PutTargets/PutRule/DescribeRule` trên rule `StepFunctionsGetEventsForStepFunctionsExecutionRule`; `lambda:InvokeFunction` 3 Lambda |
| Child `extract-audio` | `statemachine/extract-audio.asl.json` | | | thay `${ClusterArn}`, `${FfmpegTaskDefinitionArn}`, `${PrivateSubnet1}`, `${PrivateSubnet2}`, `${SecurityGroupId}` (AppSg) | `ecs:RunTask` task def ffmpeg, `ecs:StopTask/DescribeTasks`, `ecs:TagResource`, `iam:PassRole` task role + execution role; rule `StepFunctionsGetEventsForECSTaskRule` |
| `transcribe-step` | `lambdas/transcribe_step/` | `handler.handler` | ngoài VPC | `RECORDINGS_BUCKET` | `transcribe:StartTranscriptionJob/GetTranscriptionJob/DeleteTranscriptionJob/TagResource` job `ss-*`; S3 đọc `derived/*/audio.m4a`, `derived/*/transcribe.json`, ghi `derived/*/transcript.json`. theo tài liệu Transcribe (identity-based policy examples), role gọi `StartTranscriptionJob` phải có `s3:GetObject` file âm thanh và `s3:PutObject` chỗ ghi output (`derived/*/transcribe.json`) |
| `summarize` | `lambdas/summarize/` (handler.py + llm.py) | `handler.handler`, reserved concurrency 3, timeout 5 phút | ngoài VPC | `RECORDINGS_BUCKET`, `LLM_PROVIDER=openai`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_SECRET_ARN` | đọc `derived/*/transcript.json`, ghi `derived/*/summary.json`; `secretsmanager:GetSecretValue` đúng secret LLM. Đổi sang Bedrock: `LLM_PROVIDER=bedrock`, `LLM_MODEL=<inference profile>`, thêm `bedrock:InvokeModel` |
| `publish` | `lambdas/dispatcher/` | `publish.handler` | trong VPC (AppSg) | `RECORDINGS_BUCKET`, `DB_HOST`, `DB_NAME`, `DB_SECRET_ARN` | đọc `derived/*/transcript.json`, `summary.json`; đọc secret RDS |
| `status-sync` | `lambdas/dispatcher/` | `status_sync.handler` | trong VPC | như publish (không cần bucket) | `states:DescribeExecution`, `GetExecutionHistory`. Rule EventBridge: source `aws.states`, detail-type `Step Functions Execution Status Change`, `stateMachineArn` = state machine cha |
| `reconciler` | `lambdas/dispatcher/` | `reconciler.handler`, timeout 5 phút | trong VPC | như publish + `STATE_MACHINE_ARN` | `s3:ListBucket` prefix `ivs/*` và `GetObject` `ivs/*/events/recording-ended.json`; `ivs:GetStream`, `StopStream`, `ListStreamKeys`, `DeleteStreamKey`, `DeleteChannel`, `ListChannels`, `ListTagsForResource`; `ivschat:DeleteRoom`; `states:StartExecution`, `DescribeExecution`, `GetExecutionHistory`. Scheduler `rate(10 minutes)` |
| `dispatcher` (đã có) | `lambdas/dispatcher/` | `handler.handler` | trong VPC | thêm `STATE_MACHINE_ARN` | thêm `states:StartExecution` state machine cha |
| API (đã có) | `backend/` | | | thêm `STATE_MACHINE_ARN` | thêm `states:StartExecution` state machine cha (xem ghi chú dưới) |

- Gói Lambda thư mục `dispatcher` giờ có 4 entry point dùng chung `handler.py`: lệnh bundling phải chép
  mọi file `.py` (`cp *.py /asset-output/`), không chỉ `handler.py`.
- Lambda trong VPC gọi Step Functions, IVS qua NAT; S3 qua gateway endpoint.
- Không đặt `STATE_MACHINE_ARN` thì dispatcher và API chỉ log `would_start_execution` (như giai đoạn 1).
- Cảnh báo SNS (Kiến trúc mục 8): execution FAILED, metric `SyncStream/Pipeline ReconcilerFixes > 0`,
  log `recording_missing_after_end`.

## Chỗ lệch với tài liệu, cần Lead sửa Claude Doc

1. SRS 6.3: input có thêm `recording_prefixes`.
2. Kiến trúc 5.3: `api-task` đang ghi "không được Step Functions", nhưng SRS 6.2 bắt API khởi động
   execution khi giáo viên bấm kết thúc sau lúc mảnh cuối đã đóng. Code chọn theo SRS: API cần đúng một
   quyền `states:StartExecution` trên state machine cha.
3. Kiến trúc 5.3: `transcribe-lambda` đã có quyền ghi `derived/*/transcribe.json`, khớp yêu cầu của
   Transcribe; `reconciler` cần thêm `ivs:StopStream`, `ListStreamKeys`,
   `DeleteStreamKey` để tự kết thúc buổi như API.
4. `summarize`: key LLM sai báo `LlmAuthError` và **không retry** (FAILED ngay), thay vì retry hết lượt
   như Kiến trúc 7.1 ghi, để E2(a) không phải chờ khoảng 15 phút.

## Chạy test

```bash
uv run --python 3.12 --with pytest --with "psycopg[binary]" --with boto3 pytest -q -p no:cacheprovider pipeline/lambdas/dispatcher/tests
uv run --python 3.12 --with pytest --with boto3 pytest -q -p no:cacheprovider pipeline/lambdas/transcribe_step/tests pipeline/lambdas/summarize/tests
```
