import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace
from uuid import uuid4

import boto3
import psycopg
from psycopg.rows import dict_row
import pytest


DISPATCHER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DISPATCHER_DIR.parents[2]


def load_dispatcher():
    spec = importlib.util.spec_from_file_location("ivs_dispatcher", DISPATCHER_DIR / "handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def dispatcher(monkeypatch, caplog):
    def forbid_aws(*args, **kwargs):
        raise AssertionError("Tests must never call real AWS")

    monkeypatch.setattr(boto3, "client", forbid_aws)
    module = load_dispatcher()
    module.LOGGER.addHandler(caplog.handler)
    try:
        yield module
    finally:
        module._discard_connection()
        module._connection_settings.cache_clear()
        module.LOGGER.removeHandler(caplog.handler)


def docker(*args, timeout=30):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=timeout,
    ).stdout.strip()


@pytest.fixture(scope="session")
def postgres():
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI is required for PostgreSQL 17 integration tests")
    try:
        docker("info", "--format", "{{.ServerVersion}}")
    except (subprocess.SubprocessError, OSError) as exc:
        pytest.skip(f"Docker is unreachable: {exc}")

    container = docker(
        "run", "-d", "--rm", "-e", "POSTGRES_PASSWORD=dispatcher-test",
        "-p", "127.0.0.1::5432", "postgres:17", timeout=240,
    )
    try:
        port = docker("port", container, "5432/tcp").rsplit(":", 1)[1]
        url = f"postgresql://postgres:dispatcher-test@127.0.0.1:{port}/postgres?sslmode=disable"
        deadline = time.monotonic() + 60
        while True:
            try:
                with psycopg.connect(url, connect_timeout=1):
                    break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    pytest.fail("PostgreSQL did not become ready: " + docker("logs", container))
                time.sleep(0.25)

        # Use the backend's documented migration entry point, never a copied schema.
        # Isolate uv's cache/environment here so concurrent backend work is untouched.
        environment = {
            **os.environ, "DATABASE_URL": url,
            "UV_PROJECT_ENVIRONMENT": str(DISPATCHER_DIR / ".migration-venv"),
            "UV_CACHE_DIR": str(DISPATCHER_DIR / ".uv-cache"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        subprocess.run(
            ["uv", "run", "--frozen", "--directory", str(REPO_ROOT / "backend"),
             "python", "-m", "app.db.migrate"],
            env=environment, check=True, capture_output=True, text=True, timeout=180,
        )
        yield url
    finally:
        docker("rm", "-f", container)


@pytest.fixture
def session_row(postgres, monkeypatch, dispatcher):
    monkeypatch.setenv("DATABASE_URL", postgres)
    class_id, session_id = uuid4(), uuid4()
    arn = f"arn:aws:ivs:us-west-2:123456789012:channel/{uuid4().hex[:12]}"
    with psycopg.connect(postgres, autocommit=True, row_factory=dict_row) as db:
        db.execute(
            """INSERT INTO classes (id, name, join_code, created_by_sub, created_at)
               VALUES (%s, 'Dispatcher test', %s, 'teacher-test', now())""",
            (class_id, uuid4().hex),
        )
        db.execute(
            """INSERT INTO sessions
                   (id, class_id, title, scheduled_at, updated_at, channel_arn, created_at)
               VALUES (%s, %s, 'IVS test', now(), '2000-01-01T00:00:00Z', %s, now())""",
            (session_id, class_id, arn),
        )
        yield SimpleNamespace(id=session_id, arn=arn, db=db, dispatcher=dispatcher)
        db.execute("DELETE FROM sessions WHERE id = %s", (session_id,))
        db.execute("DELETE FROM classes WHERE id = %s", (class_id,))


STATE_MACHINE_ARN = "arn:aws:states:us-west-2:123456789012:stateMachine:syncstream-test-pipeline"


class FakeStepFunctions:
    """Giống Step Functions Standard: cùng tên + cùng input khi đang chạy trả lại execution cũ,
    khác input thì ExecutionAlreadyExists (SRS 6.3)."""

    class exceptions:
        class ExecutionAlreadyExists(Exception):
            pass

    def __init__(self):
        self.executions = {}
        self.calls = []
        self.fail_next = None

    def start_execution(self, stateMachineArn, name, input):
        if self.fail_next:
            error, self.fail_next = self.fail_next, None
            raise error
        self.calls.append({"name": name, "input": input})
        arn = stateMachineArn.replace(":stateMachine:", ":execution:") + ":" + name
        if name in self.executions and self.executions[name] != input:
            raise self.exceptions.ExecutionAlreadyExists(name)
        self.executions[name] = input
        return {"executionArn": arn}

    def describe_execution(self, executionArn):
        return {"status": "RUNNING"}  # Execution vừa khởi động; test tự thay khi cần trạng thái khác.


@pytest.fixture
def sfn(dispatcher, monkeypatch):
    fake = FakeStepFunctions()
    monkeypatch.setenv("STATE_MACHINE_ARN", STATE_MACHINE_ARN)
    monkeypatch.setattr(dispatcher, "_stepfunctions", lambda: fake)
    return fake
