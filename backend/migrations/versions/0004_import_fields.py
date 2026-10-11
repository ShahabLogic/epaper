"""Import fields: session + tags on questions.

Revision ID: 0004_import_fields
Revises: 0003_tier_b_pool
Create Date: 2026-10-07

Slice 3 imports let a teacher record the board session ("Annual-I 2026") and free-form
tags. Session completes the board past-paper badge; tags are teacher metadata.
Both are nullable, so existing rows are untouched.
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_import_fields"
down_revision = "0003_tier_b_pool"
branch_labels = None
depends_on = None


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()
    cols = _columns(conn, "questions")
    if "session" not in cols:
        op.add_column("questions", sa.Column("session", sa.String(30), nullable=True))
    if "tags" not in cols:
        op.add_column("questions", sa.Column("tags", sa.JSON(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    cols = _columns(conn, "questions")
    if "tags" in cols:
        op.drop_column("questions", "tags")
    if "session" in cols:
        op.drop_column("questions", "session")
