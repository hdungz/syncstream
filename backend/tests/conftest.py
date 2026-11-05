import shutil
import subprocess
import time
from collections.abc import Iterator

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.migrate import migrate
from app.db.seed import seed
from app.db.session import get_engine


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
