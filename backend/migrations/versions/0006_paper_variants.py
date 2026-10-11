"""Slice 5 — A–Z anti-cheating variants.

Revision ID: 0006_paper_variants
Revises: 0005_review_and_slos
Create Date: 2026-10-07

What this migration does:

1. `papers` gains `variant_code` — the letter ("A" … "Z") printed on the cover of a
   variant paper, and `base_paper_id` — a self-reference to the paper this one is a
   sibling of. A family is therefore one base row (`base_paper_id IS NULL`, code "A")
   plus up to 25 siblings, all sharing a pattern and a blueprint.
2. An index on `base_paper_id`, because "give me this paper's family" is the query the
   paper page makes on every load.

Both columns are nullable, so every existing paper upgrades unchanged and keeps
printing exactly as it did before (an empty `variant_code` renders no variant label).

Note on SQLite: `ALTER TABLE` there cannot add a foreign key to an existing table, so
the self-reference is created on dialects that support it — PostgreSQL, the production
database — and skipped on SQLite, where it carries no enforcement anyway. This mirrors
the guard in revision 0005.
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_paper_variants"
down_revision = "0005_review_and_slos"
branch_labels = None
depends_on = None


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def _indexes(conn, table: str) -> set:
    return {i["name"] for i in sa.inspect(conn).get_indexes(table)}


def upgrade() -> None:
    conn = op.get_bind()
    cols = _columns(conn, "papers")
    can_add_fk = conn.dialect.name != "sqlite"

    if "variant_code" not in cols:
        op.add_column("papers", sa.Column("variant_code", sa.String(2), nullable=True))

    if "chapter_filter" not in cols:
        # Slice 5 also makes the generator's long-unused `chapters` argument real; the
        # value it was given has to survive on the paper so variants inherit it.
        op.add_column("papers", sa.Column("chapter_filter", sa.String(80), nullable=True))

    if "base_paper_id" not in cols:
        op.add_column("papers", sa.Column("base_paper_id", sa.Integer(), nullable=True))
        if can_add_fk:
            op.create_foreign_key(
                "fk_papers_base_paper", "papers", "papers", ["base_paper_id"], ["id"],
            )

    if "ix_papers_base_paper_id" not in _indexes(conn, "papers"):
        op.create_index("ix_papers_base_paper_id", "papers", ["base_paper_id"])


def downgrade() -> None:
    conn = op.get_bind()
    cols = _columns(conn, "papers")

    if "ix_papers_base_paper_id" in _indexes(conn, "papers"):
        op.drop_index("ix_papers_base_paper_id", table_name="papers")

    if "base_paper_id" in cols:
        if conn.dialect.name != "sqlite":
            op.drop_constraint("fk_papers_base_paper", "papers", type_="foreignkey")
        op.drop_column("papers", "base_paper_id")

    if "chapter_filter" in cols:
        op.drop_column("papers", "chapter_filter")

    if "variant_code" in cols:
        op.drop_column("papers", "variant_code")
