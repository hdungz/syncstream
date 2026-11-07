"""Buổi học chỉ kết thúc khi giáo viên bấm; lưu từng mảnh ghi hình và tín hiệu phát.

- `session_recordings`: mỗi lần IVS ghi một thư mục riêng (khi OBS rớt quá cửa sổ nối của IVS)
  là một dòng. Giai đoạn 2 nối các mảnh thành một bản xem lại.
- `sessions.stream_online`, `stream_state_at`: OBS đang có tín hiệu hay không, theo sự kiện mới nhất.
- Bỏ `extra_recording_count`: thay bằng số dòng trong `session_recordings`.
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_recordings_stream_online"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "session_recordings",
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("prefix", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('RECORDING', 'ENDED', 'FAILED')", name="ck_session_recordings_status"),
    )
    op.add_column("sessions", sa.Column("stream_online", sa.Boolean(), nullable=False,
                                        server_default=sa.text("false")))
    op.add_column("sessions", sa.Column("stream_state_at", sa.DateTime(timezone=True)))
    # Buổi cũ đã RECORDED: chép mảnh đã biết sang bảng mới để không mất dấu.
    op.execute("""
        INSERT INTO session_recordings (session_id, prefix, status, started_at, ended_at)
        SELECT id, recording_prefix, 'ENDED', recording_started_at, recorded_at
        FROM sessions WHERE recording_prefix IS NOT NULL
    """)
    op.drop_column("sessions", "extra_recording_count")


def downgrade() -> None:
    op.add_column("sessions", sa.Column("extra_recording_count", sa.Integer(), nullable=False,
                                        server_default=sa.text("0")))
    op.drop_column("sessions", "stream_state_at")
    op.drop_column("sessions", "stream_online")
    op.drop_table("session_recordings")
