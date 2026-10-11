"""Slice 7 — paper version history, near-duplicate decisions, and the takedown audit guard.

Revision ID: 0010_history_and_duplicates
Revises: 0009_slo_tagging
Create Date: 2026-10-08

1. `paper_revisions` — one snapshot per meaningful moment in a paper's life (create,
   export, edit, restore, and a baseline for papers that predate this table). Append-only.
2. `duplicate_decisions` — a reviewer's ruling on a near-duplicate pair (D-02). Append-only.

Both new tables are guarded by the same database trigger as the audit tables (R-48). The
guard is installed here only for the two new tables. The 0008 migration keeps its own
fixed tuple, so replaying history on a fresh database still works.

Everything is additive: no existing row changes meaning.
"""
from alembic import op
import sqlalchemy as sa

from app.append_only import drop_guards, install_guards

revision = "0010_history_and_duplicates"
down_revision = "0009_slo_tagging"
branch_labels = None
depends_on = None

NEW_APPEND_ONLY = ("paper_revisions", "duplicate_decisions")


def _tables(conn) -> set:
    return set(sa.inspect(conn).get_table_names())


def upgrade() -> None:
    conn = op.get_bind()
    existing = _tables(conn)

    if "paper_revisions" not in existing:
        op.create_table(
            "paper_revisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id"), nullable=False),
            sa.Column("revision_no", sa.Integer(), nullable=False),
            sa.Column("action", sa.String(12), nullable=False),
            sa.Column("note", sa.String(300), nullable=True),
            sa.Column("content_hash", sa.String(64), nullable=False),
            sa.Column("snapshot", sa.JSON(), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("actor_email", sa.String(200), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("paper_id", "revision_no", name="uq_paper_revision_no"),
        )
        op.create_index("ix_paper_revisions_paper_id", "paper_revisions", ["paper_id"])
        op.create_index("ix_paper_revisions_content_hash", "paper_revisions", ["content_hash"])

    if "duplicate_decisions" not in existing:
        op.create_table(
            "duplicate_decisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
            sa.Column("question_low_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
            sa.Column("question_high_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
            sa.Column("decision", sa.String(20), nullable=False),
            sa.Column("similarity", sa.Float(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("actor_email", sa.String(200), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_duplicate_decisions_school_id", "duplicate_decisions", ["school_id"])
        op.create_index("ix_duplicate_decisions_question_low_id", "duplicate_decisions",
                        ["question_low_id"])
        op.create_index("ix_duplicate_decisions_question_high_id", "duplicate_decisions",
                        ["question_high_id"])

    install_guards(conn, NEW_APPEND_ONLY)


def downgrade() -> None:
    conn = op.get_bind()
    drop_guards(conn, NEW_APPEND_ONLY)
    op.drop_table("duplicate_decisions")
    op.drop_table("paper_revisions")
