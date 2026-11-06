"""Tạo dữ liệu lớp học, buổi học và chỉ mục tìm kiếm tiếng Việt."""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "classes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("join_code", sa.Text(), nullable=False, unique=True),
        sa.Column("created_by_sub", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "enrollments",
        sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_sub", sa.Text(), primary_key=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('teacher', 'student')", name="ck_enrollments_role"),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_status", sa.Text(), nullable=False, server_default="SCHEDULED"),
        sa.Column("recording_status", sa.Text(), nullable=False, server_default="NONE"),
        sa.Column("processing_status", sa.Text(), nullable=False, server_default="NOT_STARTED"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channel_arn", sa.Text()),
        sa.Column("chat_room_arn", sa.Text()),
        sa.Column("recording_prefix", sa.Text()),
        sa.Column("execution_arn", sa.Text()),
        sa.Column("failed_step", sa.Text()),
        sa.Column("failure_reason", sa.Text()),
        sa.Column("extra_recording_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("live_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("recording_started_at", sa.DateTime(timezone=True)),
        sa.Column("recorded_at", sa.DateTime(timezone=True)),
        sa.Column("processing_started_at", sa.DateTime(timezone=True)),
        sa.Column("ready_at", sa.DateTime(timezone=True)),
        sa.Column("failed_at", sa.DateTime(timezone=True)),
        sa.Column("summary", sa.Text()),
        sa.Column("duration_s", sa.Float()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("session_status IN ('SCHEDULED', 'LIVE', 'ENDED')", name="ck_sessions_session_status"),
        sa.CheckConstraint("recording_status IN ('NONE', 'RECORDING', 'RECORDED', 'RECORDING_FAILED')",
                           name="ck_sessions_recording_status"),
        sa.CheckConstraint("processing_status IN ('NOT_STARTED', 'PROCESSING', 'READY', 'FAILED')",
                           name="ck_sessions_processing_status"),
    )
    op.create_index("ix_sessions_class_id_scheduled_at", "sessions", ["class_id", "scheduled_at"])
    op.create_index("ix_sessions_channel_arn", "sessions", ["channel_arn"], unique=True)
    op.create_table(
        "chapters",
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ord", sa.Integer(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("start_s", sa.Float(), nullable=False),
    )
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    # Hàm bất biến cho phép dùng unaccent trong cột GENERATED STORED.
    op.execute("""
        CREATE FUNCTION public.f_unaccent(text) RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$
    """)
    op.execute("""
        CREATE TABLE transcript_chunks (
            session_id uuid REFERENCES sessions(id) ON DELETE CASCADE,
            no integer,
            start_s double precision NOT NULL,
            end_s double precision NOT NULL,
            text text NOT NULL,
            tsv tsvector GENERATED ALWAYS AS
                (to_tsvector('simple', public.f_unaccent(text))) STORED,
            PRIMARY KEY (session_id, no)
        )
    """)
    op.execute("CREATE INDEX ix_transcript_chunks_tsv ON transcript_chunks USING gin (tsv)")


def downgrade() -> None:
    op.drop_table("transcript_chunks")
    op.execute("DROP FUNCTION public.f_unaccent(text)")
    op.drop_table("chapters")
    op.drop_table("sessions")
    op.drop_table("enrollments")
    op.drop_table("classes")
    # Extension có thể được bảng hoặc ứng dụng khác dùng chung.
