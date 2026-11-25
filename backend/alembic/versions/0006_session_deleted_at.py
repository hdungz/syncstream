"""S3.07: giáo viên xóa buổi học.

`sessions.deleted_at`: buổi đã có bản ghi chỉ bị ẩn (không xóa dòng), vì bản ghi gốc trên S3 không được sửa hay xóa
(FR-08) và còn khôi phục được nếu xóa nhầm. Buổi chưa từng phát thì API xóa hẳn dòng cùng kênh IVS và phòng chat,
không dùng cột này. Mọi truy vấn cho người dùng (danh sách, xem buổi, tìm kiếm, trợ giảng, Modules) bỏ qua buổi có
`deleted_at`; dispatcher, reconciler và pipeline vẫn xử lý buổi như cũ.
"""

import sqlalchemy as sa

from alembic import op

revision = "0006_session_deleted_at"
down_revision = "0005_modules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("deleted_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("sessions", "deleted_at")
