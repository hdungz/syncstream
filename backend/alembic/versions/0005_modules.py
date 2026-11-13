"""S3: Modules kiểu Canvas: mục học phần, dòng nội dung (chữ, file, link, buổi học, bài tập) và bài nộp.

File tài liệu và bài nộp nằm ở bucket tài liệu riêng (không phải bucket ghi hình); DB chỉ giữ key, tên, kích thước.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_modules"
down_revision = "0004_search_unaccent_config"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "modules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("class_id", sa.Uuid(), sa.ForeignKey("classes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_modules_class_id_position", "modules", ["class_id", "position"])
    op.create_table(
        "module_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("module_id", sa.Uuid(), sa.ForeignKey("modules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text()),
        sa.Column("url", sa.Text()),
        sa.Column("file_key", sa.Text()),
        sa.Column("file_name", sa.Text()),
        sa.Column("file_size", sa.BigInteger()),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("sessions.id", ondelete="SET NULL")),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("points", sa.Float()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("kind IN ('text', 'file', 'link', 'session', 'assignment')", name="ck_module_items_kind"),
    )
    op.create_index("ix_module_items_module_id_position", "module_items", ["module_id", "position"])
    op.create_table(
        "submissions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("module_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_sub", sa.Text(), nullable=False),
        sa.Column("student_name", sa.Text(), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("file_key", sa.Text()),
        sa.Column("file_name", sa.Text()),
        sa.Column("file_size", sa.BigInteger()),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("grade", sa.Float()),
        sa.Column("feedback", sa.Text()),
        sa.Column("graded_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("item_id", "student_sub", name="uq_submissions_item_student"),
    )


def downgrade() -> None:
    op.drop_table("submissions")
    op.drop_table("module_items")
    op.drop_table("modules")
