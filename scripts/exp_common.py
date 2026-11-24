"""Phần dùng chung cho script thực nghiệm E1, E2, E3 (SRS 8.1).

- `Env`: đọc tên tài nguyên từ output của các stack CDK theo stage (mặc định dev, đổi bằng SYNCSTREAM_STAGE),
  không ghi cứng ARN.
- `run_sql`: RDS nằm trong private subnet nên máy cá nhân không nối thẳng được. Hàm này chạy một ECS task tạm
  bằng chính task definition của API (đã có biến kết nối DB và quyền đọc secret), ghi đè lệnh bằng một đoạn
  Python chạy câu SQL rồi in kết quả JSON ra log, sau đó đọc log về. Task tự dừng khi chạy xong (khoảng 1 phút).

Profile AWS lấy từ AWS_PROFILE (mặc định hdung). Kết quả ghi vào scripts/out/ (đã gitignore).
"""

import json
import math
import os
import pathlib
import time
from functools import cached_property

import boto3

REGION = os.environ.get("SYNCSTREAM_REGION", "ap-south-1")
STAGE = os.environ.get("SYNCSTREAM_STAGE", "dev")
PROFILE = os.environ.get("AWS_PROFILE", "hdung")
OUT = pathlib.Path(__file__).with_name("out")

# Đoạn chạy trong container API: đọc danh sách câu lệnh từ biến môi trường, chạy trong một transaction,
# in mỗi kết quả SELECT/RETURNING thành một dòng JSON có tiền tố để dễ lọc trong log.
_SQL_RUNNER = r"""
import json, os, sqlalchemy as sa
from app.db.config import database_url
engine = sa.create_engine(database_url())
out = []
with engine.begin() as conn:
    for sql, params in json.loads(os.environ["EXP_SQL"]):
        res = conn.execute(sa.text(sql), params)
        out.append([dict(r._mapping) for r in res] if res.returns_rows else res.rowcount)
print("EXP_RESULT " + json.dumps(out, default=str), flush=True)
"""


class Env:
    def __init__(self, stage: str = STAGE):
        self.stage = stage
        self.session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        self.account = self.client("sts").get_caller_identity()["Account"]

    def client(self, name: str):
        return self.session.client(name)

    def _outputs(self, stack: str) -> dict:
        res = self.client("cloudformation").describe_stacks(StackName=f"SyncStream-{self.stage}-{stack}")
        return {o["OutputKey"]: o["OutputValue"] for o in res["Stacks"][0].get("Outputs", [])}

    @cached_property
    def pipeline(self) -> dict:
        return self._outputs("Pipeline")

    @property
    def bucket(self) -> str:
        if self.stage == "dev":
            return f"syncstream-recordings-{self.account}"
        return f"syncstream-recordings-{self.stage}-{self.account}"

    @property
    def state_machine_arn(self) -> str:
        return self.pipeline["PipelineStateMachineArn"]

    @property
    def cluster(self) -> str:
        return self.pipeline["ClusterName"]

    @property
    def api_service(self) -> str:
        return "syncstream-api" if self.stage == "dev" else f"syncstream-{self.stage}-api"

    def execution_arn(self, session_id: str) -> str:
        return self.state_machine_arn.replace(":stateMachine:", ":execution:", 1) + f":ss-{session_id}"

    def channel_arn(self, name: str) -> str:
        """ARN đúng định dạng của một kênh không tồn tại (E1 không gọi CreateChannel, SRS 8.1)."""
        return f"arn:aws:ivs:{REGION}:{self.account}:channel/{name}"

    def run_sql(self, statements: list[tuple[str, dict]], timeout_s: int = 600) -> list:
        """Chạy các câu SQL trong một transaction bằng ECS task tạm; trả về kết quả từng câu."""
        return self.run_in_api_task(_SQL_RUNNER, {"EXP_SQL": json.dumps(statements, default=str)}, timeout_s)

    def run_in_api_task(self, code: str, environment: dict[str, str], timeout_s: int = 600):
        """Chạy một đoạn Python trong ECS task tạm dùng task definition (và IAM role) của API.

        Đoạn code phải in đúng một dòng "EXP_RESULT <json>"; hàm trả về phần JSON đó.
        """
        ecs = self.client("ecs")
        svc = ecs.describe_services(cluster=self.cluster, services=[self.api_service])["services"][0]
        task_def = svc["taskDefinition"]
        if sum(len(k) + len(v) for k, v in environment.items()) + len(code) > 7500:
            raise ValueError("Override quá lớn (giới hạn 8 KB cho một task); chia nhỏ ra")
        task = ecs.run_task(
            cluster=self.cluster, taskDefinition=task_def, launchType="FARGATE", count=1,
            networkConfiguration=svc["networkConfiguration"], startedBy="syncstream-experiment",
            overrides={"containerOverrides": [{
                "name": "api", "command": ["python", "-c", code],
                "environment": [{"name": k, "value": v} for k, v in environment.items()],
            }]},
        )
        if task.get("failures"):
            raise RuntimeError(f"run_task lỗi: {task['failures']}")
        task_arn = task["tasks"][0]["taskArn"]
        ecs.get_waiter("tasks_stopped").wait(cluster=self.cluster, tasks=[task_arn],
                                             WaiterConfig={"Delay": 6, "MaxAttempts": timeout_s // 6})
        desc = ecs.describe_tasks(cluster=self.cluster, tasks=[task_arn])["tasks"][0]
        container = desc["containers"][0]
        lines = self._task_logs(task_def, task_arn)
        result = next((ln[len("EXP_RESULT "):] for ln in lines if ln.startswith("EXP_RESULT ")), None)
        if container.get("exitCode") != 0 or result is None:
            tail = "\n".join(lines[-20:])
            raise RuntimeError(f"Task tạm lỗi (exit {container.get('exitCode')}, {desc.get('stoppedReason')}):\n{tail}")
        return json.loads(result)

    def _task_logs(self, task_def: str, task_arn: str) -> list[str]:
        td = self.client("ecs").describe_task_definition(taskDefinition=task_def)["taskDefinition"]
        cfg = td["containerDefinitions"][0]["logConfiguration"]["options"]
        stream = f"{cfg['awslogs-stream-prefix']}/api/{task_arn.rsplit('/', 1)[-1]}"
        logs = self.client("logs")
        for _ in range(10):  # log có thể đến chậm vài giây sau khi task dừng
            try:
                events = logs.get_log_events(logGroupName=cfg["awslogs-group"], logStreamName=stream,
                                             startFromHead=True)["events"]
                if any(e["message"].startswith("EXP_RESULT ") for e in events):
                    return [e["message"] for e in events]
            except logs.exceptions.ResourceNotFoundException:
                pass
            time.sleep(3)
        return []


def save(name: str, data) -> pathlib.Path:
    OUT.mkdir(exist_ok=True)
    path = OUT / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str))
    return path


def load(name: str):
    path = OUT / name
    return json.loads(path.read_text()) if path.exists() else None


def percentile(values: list[float], p: float) -> float | None:
    """Phân vị kiểu nearest-rank (đủ cho 20–40 mẫu)."""
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, math.ceil(p / 100 * len(ordered)) - 1))
    return ordered[k]
