"""S2.09: đánh dấu buổi đã dọn kênh IVS và phòng chat sau khi RECORDED.

`sessions.ivs_cleaned_at`: reconciler đặt khi đã xóa xong (hoặc không còn) kênh và phòng chat của buổi, để lần
chạy sau không gọi DeleteChannel/DeleteRoom lại cho mọi buổi cũ. `channel_arn` giữ nguyên vì API xem lại cần nó
để dựng đường dẫn bản ghi và Path của signed cookie.
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_ivs_cleaned_at"
down_revision = "0002_recordings_stream_online"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("ivs_cleaned_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("sessions", "ivs_cleaned_at")
