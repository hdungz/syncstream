import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.config import database_url
from app.db.migrate import migrate
from app.db.models import Base, ClassRow, SessionRow
from app.db.seed import seed
from app.db.session import get_engine


def test_migration_idempotent(fresh_database):
    migrate()
    migrate()
    with get_engine().connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0002_recordings_stream_online"
        assert connection.scalar(select(func.count()).select_from(SessionRow)) == 3


def test_concurrent_migrations(postgres):
    # Tiến trình riêng phản ánh các task khởi động đồng thời, kể cả lần tạo bảng đầu tiên.
    name = "migration_" + uuid4().hex
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        url = database_url().set(database=name).render_as_string(hide_password=False)
        env = {**os.environ, "DATABASE_URL": url}

        def run() -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, "-m", "app.db.migrate"], env=env,
                                  capture_output=True, text=True, timeout=30)
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: run(), range(2)))
        assert all(result.returncode == 0 for result in results), [r.stderr for r in results]
    finally:
        with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))


def test_seed_idempotent(fresh_database):
    with Session(get_engine()) as db, db.begin():
        before = db.scalar(select(ClassRow)).created_at
        seed(db)
        seed(db)
        assert db.scalar(select(func.count()).select_from(ClassRow)) == 1
        assert db.scalar(select(func.count()).select_from(SessionRow)) == 3
        assert db.scalar(select(ClassRow)).created_at == before


def test_migration_matches_models(postgres):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    with get_engine().connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_database_env_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key, value in {"DB_HOST": "localhost", "DB_NAME": "syncstream", "DB_USER": "api",
                       "DB_PASSWORD": "p@ss:/?#% word"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("DB_SSLMODE", raising=False)
    monkeypatch.delenv("DB_PORT", raising=False)
    url = database_url()
    assert url.port == 5432 and url.query["sslmode"] == "require"
    assert "p%40ss%3A%2F%3F%23%25 word" in url.render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:local@localhost/demo?sslmode=disable")
    assert database_url().drivername == "postgresql+psycopg"
    assert database_url().database == "demo"
