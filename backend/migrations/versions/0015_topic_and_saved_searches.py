"""Phase D: questions.topic and saved searches.

Revision ID: 0015_topic_and_saved_searches
Revises: 0014_pdf_library
Create Date: 2026-10-10

Additive only. `topic` is nullable: existing rows keep NULL until someone tags them.
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_topic_and_saved_searches"
down_revision = "0014_pdf_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("questions", sa.Column("topic", sa.String(120), nullable=True))
    op.create_index("ix_questions_topic", "questions", ["topic"])
    op.create_table(
        "saved_searches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("scope", sa.String(10), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_saved_searches_school_id", "saved_searches", ["school_id"])
    op.create_index("ix_saved_searches_owner_user_id", "saved_searches", ["owner_user_id"])


def downgrade() -> None:
    op.drop_index("ix_saved_searches_owner_user_id", table_name="saved_searches")
    op.drop_index("ix_saved_searches_school_id", table_name="saved_searches")
    op.drop_table("saved_searches")
    op.drop_index("ix_questions_topic", table_name="questions")
    with op.batch_alter_table("questions") as batch:
        batch.drop_column("topic")
