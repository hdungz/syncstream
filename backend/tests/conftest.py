import shutil
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import boto3
import psycopg
import pytest

from app import search_ai
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.migrate import migrate
from app.db.seed import seed
from app.db.session import get_engine
from app.aws import AwsGateway, ChannelInfo, get_aws
from app.main import app


@pytest.fixture(autouse=True)
def no_real_aws(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Tests must inject fake AWS clients")
    monkeypatch.setattr(boto3, "client", forbidden)


class FakeAws:
    def __init__(self):
        self.calls = []
        self.objects: dict[str, int] = {}
        self.fail_room = False
        self.private_key = ec.generate_private_key(ec.SECP384R1())
        self.cloudfront_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.signer = AwsGateway()
        self.signer._clients["secretsmanager"] = self

    def get_secret_value(self, **kwargs):
        self.calls.append(("get_secret_value", kwargs))
        key = self.cloudfront_private_key if kwargs["SecretId"] == "local-cloudfront-key" else self.private_key
        return {"SecretString": key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()}

    def create_channel(self, session_id, class_id):
        self.calls.append(("create_channel", session_id, class_id))
        return ChannelInfo(f"arn:channel:{session_id}", "https://playback.example/live.m3u8", "ingest.example")

    def get_channel(self, arn):
        self.calls.append(("get_channel", arn))
        return ChannelInfo(arn, "https://playback.example/live.m3u8", "ingest.example")

    def delete_channel(self, arn):
        self.calls.append(("delete_channel", arn))

    def get_stream_key(self, arn):
        self.calls.append(("get_stream_key", arn))
        return "local-stream-key"

    def end_broadcast(self, arn):
        self.calls.append(("end_broadcast", arn))
        if getattr(self, "fail_end", False):
            raise RuntimeError("ivs down")

    def start_pipeline(self, session_id, execution_input):
        self.calls.append(("start_pipeline", session_id, execution_input))
        if getattr(self, "fail_pipeline", False):
            raise RuntimeError("states down")
        return f"arn:aws:states:local:1:execution:pipeline:ss-{session_id}"

    def create_room(self, session_id, class_id):
        self.calls.append(("create_room", session_id, class_id))
        if self.fail_room:
            raise RuntimeError("room failed")
        return f"arn:room:{session_id}"

    def delete_room(self, arn):
        self.calls.append(("delete_room", arn))

    def sign_playback_token(self, channel_arn, ttl):
        self.calls.append(("sign_playback_token", channel_arn, ttl))
        return self.signer.sign_playback_token(channel_arn, ttl)

    def sign_cloudfront_cookies(self, resource_url, ttl):
        self.calls.append(("sign_cloudfront_cookies", resource_url, ttl))
        return self.signer.sign_cloudfront_cookies(resource_url, ttl)

    # Bucket tài liệu giả: `objects` là các key đã "tải lên" (test tự thêm) và kích thước.
    def presign_upload(self, key, content_type, size, ttl=900):
        self.calls.append(("presign_upload", key, content_type, size))
        return f"https://materials.example.test/{key}?put"

    def presign_download(self, key, file_name, inline, ttl=900):
        self.calls.append(("presign_download", key, file_name, inline))
        return f"https://materials.example.test/{key}?get"

    def material_size(self, key):
        return self.objects.get(key)

    def delete_material(self, key):
        self.calls.append(("delete_material", key))
        self.objects.pop(key, None)

    def display_name(self, username):
        self.calls.append(("display_name", username))
        return "Tên hiển thị"

    def create_chat_token(self, room_arn, user_id, display_name, capabilities):
        self.calls.append(("create_chat_token", room_arn, user_id, display_name, capabilities))
        return "local-chat-token", datetime(2030, 1, 1, tzinfo=UTC)


class FakeLlm:
    """LLM giả cho tìm kiếm: mặc định coi như tắt (giống chạy ở máy); test đặt `answer` hoặc `error`."""

    def __init__(self):
        self.answer: str | None = None
        self.error: Exception | None = None
        self.answers: list[str] = []
        self.prompts: list[str] = []
        self.images: list[list[bytes]] = []
        self.schemas: list[dict | None] = []


@pytest.fixture
def fake_aws(monkeypatch):
    monkeypatch.setenv("IVS_PLAYBACK_KEY_SECRET_ID", "local-key")
    monkeypatch.setenv("CLOUDFRONT_SIGNING_KEY_SECRET_ID", "local-cloudfront-key")
    monkeypatch.setenv("CLOUDFRONT_KEY_PAIR_ID", "local-key-pair-id")
    monkeypatch.setenv("CLOUDFRONT_DOMAIN", "cdn.example.test")
    gateway = FakeAws()
    gateway.llm = FakeLlm()

    def llm_json(system, user, images=None, schema=None):
        gateway.llm.prompts.append(user)
        gateway.llm.images.append(images or [])
        gateway.llm.schemas.append(schema)
        if gateway.llm.error:
            raise gateway.llm.error
        if gateway.llm.answers:  # lần lượt từng câu trả lời (thử gọi lại khi kết quả hỏng)
            return gateway.llm.answers.pop(0)
        if gateway.llm.answer is None:
            raise RuntimeError("LLM_MODEL chưa đặt")
        return gateway.llm.answer

    gateway.llm_json = llm_json
    search_ai._cache.clear()
    app.dependency_overrides[get_aws] = lambda: gateway
    try:
        yield gateway
    finally:
        del app.dependency_overrides[get_aws]


def docker(*args: str, timeout: int = 30) -> str:
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True,
                          timeout=timeout).stdout.strip()


@pytest.fixture(scope="session")
def postgres() -> Iterator[str]:
    if shutil.which("docker") is None:
        pytest.skip("Cần Docker để chạy kiểm thử PostgreSQL 17")
    try:
        docker("info", "--format", "{{.ServerVersion}}")
    except (subprocess.SubprocessError, OSError) as exc:
        pytest.skip(f"Không kết nối được Docker: {exc}")
    container = docker("run", "-d", "--rm", "-e", "POSTGRES_PASSWORD=test",
                       "-p", "127.0.0.1::5432", "postgres:17", timeout=240)
    try:
        port = docker("port", container, "5432/tcp").rsplit(":", 1)[1]
        url = f"postgresql+psycopg://postgres:test@127.0.0.1:{port}/postgres?sslmode=disable"
        deadline = time.monotonic() + 60
        while True:
            try:
                with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://"),
                                     connect_timeout=1):
                    break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    pytest.fail("PostgreSQL không sẵn sàng trong 60 giây: " + docker("logs", container))
                time.sleep(0.25)
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_URL", url)
            migrate()
            yield url
            get_engine().dispose()
    finally:
        docker("rm", "-f", container)


@pytest.fixture
def fresh_database(postgres: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", postgres)
    monkeypatch.setenv("DEBUG_AUTH", "1")
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE classes, enrollments, sessions, chapters, transcript_chunks CASCADE"))
    with Session(get_engine()) as db, db.begin():
        seed(db)
