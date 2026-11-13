"""S2.08: cấu hình full-text bỏ dấu để ts_headline tô đúng từ khóa trong đoạn có dấu.

Cột `tsv` đã bỏ dấu (`to_tsvector('simple', f_unaccent(text))`) nhưng `ts_headline('simple', text, ...)` chạy trên
chữ gốc có dấu nên không khớp từ nào và trả về đầu đoạn. `vi_unaccent` = `simple` + từ điển `unaccent` cho các từ
không phải ASCII, nên "điện" được so như "dien" mà đoạn trích vẫn giữ nguyên dấu.
"""

from alembic import op

revision = "0004_search_unaccent_config"
down_revision = "0003_ivs_cleaned_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TEXT SEARCH CONFIGURATION public.vi_unaccent (COPY = pg_catalog.simple)")
    op.execute(
        "ALTER TEXT SEARCH CONFIGURATION public.vi_unaccent "
        "ALTER MAPPING FOR word, hword, hword_part WITH public.unaccent, pg_catalog.simple"
    )


def downgrade() -> None:
    op.execute("DROP TEXT SEARCH CONFIGURATION public.vi_unaccent")
