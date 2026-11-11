"""Lambda `status-sync` (S2.05; SRS 6.2 dòng cuối; Kiến trúc mục 2). Entry point: status_sync.handler.

Nhận `Step Functions Execution Status Change` qua EventBridge. Sự kiện có thể đến trễ, trùng, sai
thứ tự, nên KHÔNG tin trạng thái trong sự kiện: gọi `DescribeExecution` lấy trạng thái hiện tại rồi
đồng bộ có điều kiện. Reconciler (trường hợp 4) dùng lại `sync_execution`.

- RUNNING (kể cả sau Redrive)   NOT_STARTED/FAILED → PROCESSING, xóa failed_step
- SUCCEEDED                     → READY nếu publish chưa đặt (bù)
- FAILED, TIMED_OUT, ABORTED    NOT_STARTED/PROCESSING → FAILED, kèm failed_step từ lịch sử execution

Chỉ execution mới nhất của buổi được ghi: `ss-{id}` < `ss-{id}-r1` < `ss-{id}-r2`… (SRS 6.3).
"""

import logging
import re
from functools import cache

import boto3
from botocore.config import Config

import handler as base

STEPS = ("EXTRACT_AUDIO", "TRANSCRIBE", "SUMMARIZE", "PUBLISH")
NAME_RE = re.compile(r"^ss-(?P<id>[0-9a-f-]{36})(?:-r(?P<rerun>\d+))?$")
TERMINAL_FAILURES = ("FAILED", "TIMED_OUT", "ABORTED")


@cache
def _stepfunctions():
    return boto3.client("stepfunctions", config=Config(
        connect_timeout=5, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 3}))


def parse_execution(arn):
    """(session_id, số lần chạy lại) từ ARN execution, hoặc None nếu không phải execution của buổi."""
    match = NAME_RE.match(arn.rsplit(":", 1)[-1]) if arn else None
    return (match["id"], int(match["rerun"] or 0)) if match else None


def failed_step(execution_arn):
    """Bước cuối cùng được vào trước khi execution dừng; TRANSCRIBE_WAIT/CHECK quy về TRANSCRIBE."""
    client = _stepfunctions()
    token = None
    while True:
        kwargs = {"executionArn": execution_arn, "reverseOrder": True, "maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        page = client.get_execution_history(**kwargs)
        for event in page["events"]:
            details = event.get("stateEnteredEventDetails")
            if details:
                return next((s for s in STEPS if details["name"].startswith(s)), details["name"])
        token = page.get("nextToken")
        if not token:
            return None


def sync_execution(connection, execution_arn, description=None):
    """Đồng bộ trạng thái một execution về RDS. Trả danh sách cột đã đổi."""
    parsed = parse_execution(execution_arn)
    if not parsed:
        return []
    session_id, rerun = parsed
    description = description or _stepfunctions().describe_execution(executionArn=execution_arn)
    status = description["status"]
    step = failed_step(execution_arn) if status in TERMINAL_FAILURES else None
    reason = " ".join(x for x in (description.get("error"), description.get("cause")) if x)[:1000] or status

    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT processing_status, execution_arn FROM sessions WHERE id = %s FOR UPDATE",
                       (session_id,))
        row = cursor.fetchone()
        if row is None:
            return []
        stored = parse_execution(row["execution_arn"])
        if stored and stored[0] == session_id and stored[1] > rerun:
            return []  # Sự kiện của một execution cũ hơn execution đang theo dõi.
        if status in ("RUNNING", "PENDING_REDRIVE"):
            cursor.execute(
                """UPDATE sessions SET processing_status = 'PROCESSING', execution_arn = %s,
                       processing_started_at = coalesce(processing_started_at, now()),
                       failed_step = NULL, failure_reason = NULL, updated_at = now()
                   WHERE id = %s AND processing_status IN ('NOT_STARTED', 'FAILED') RETURNING id""",
                (execution_arn, session_id))
            changed = ["processing_status"]
        elif status == "SUCCEEDED":
            cursor.execute(
                """UPDATE sessions SET processing_status = 'READY', ready_at = coalesce(ready_at, now()),
                       execution_arn = %s, failed_step = NULL, failure_reason = NULL, updated_at = now()
                   WHERE id = %s AND processing_status <> 'READY' RETURNING id""",
                (execution_arn, session_id))
            changed = ["processing_status"]
        elif status in TERMINAL_FAILURES:
            cursor.execute(
                """UPDATE sessions SET processing_status = 'FAILED', execution_arn = %s, failed_step = %s,
                       failure_reason = %s, failed_at = now(), updated_at = now()
                   WHERE id = %s AND processing_status IN ('NOT_STARTED', 'PROCESSING') RETURNING id""",
                (execution_arn, step, reason, session_id))
            changed = ["processing_status", "failed_step"]
        else:
            return []
        if cursor.fetchone() is None:
            return []
    fields = {"session_id": session_id, "execution_arn": execution_arn, "message": "execution_synced",
              "execution_status": status, "changed": changed}
    if step:
        fields.update(failed_step=step, failure_reason=reason)
    base._log(fields, logging.ERROR if status in TERMINAL_FAILURES else logging.INFO)
    return changed


def handler(event, context):
    arn = (event.get("detail") or {}).get("executionArn")
    if event.get("detail-type") != "Step Functions Execution Status Change" or not parse_execution(arn):
        base._log({"message": "ignored_event", "detail_type": event.get("detail-type"), "execution_arn": arn})
        return {"changed": []}
    try:
        changed = sync_execution(base._get_connection(), arn)
    except Exception:
        base._discard_connection()
        raise
    return {"changed": changed}
