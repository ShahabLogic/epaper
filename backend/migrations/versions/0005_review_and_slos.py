"""Slice 4 — question-bank CRUD, the flag/review queue, and SLO tagging.

Revision ID: 0005_review_and_slos
Revises: 0004_import_fields
Create Date: 2026-10-07

What this migration does:

1. `questions` gains authorship and lifecycle columns: `created_by_user_id`,
   `updated_at`, `archived_at` (soft delete — a question printed on an existing paper
   is never destroyed) and `derived_from_id` (a copy made from the shared bank).
2. `slos` — student learning outcomes, carrying the same six provenance fields as a
   question, plus `cognitive_level` matching the board's own Table 2 grouping.
3. `question_slos` — the many-to-many tagging between a question and an SLO.
4. `question_flags` — the review queue: who flagged what, why, and how it was resolved.

Everything added is nullable or defaulted, so an existing install upgrades in place and
no question changes visibility as a result of this revision.

Note on SQLite: `ALTER TABLE` there cannot add a foreign key to an existing table (batch
mode would have to rebuild a table whose original constraints are unnamed), so the two
`questions` foreign keys are created on dialects that support it — PostgreSQL, the
production database — and skipped on SQLite, where they carry no enforcement anyway.
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_review_and_slos"
down_revision = "0004_import_fields"
branch_labels = None
depends_on = None


def _has_table(conn, name: str) -> bool:
    return name in sa.inspect(conn).get_table_names()


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()

    # ---- 1. questions: authorship + lifecycle ---------------------------------
    cols = _columns(conn, "questions")
    can_add_fk = conn.dialect.name != "sqlite"
    if "created_by_user_id" not in cols:
        op.add_column("questions", sa.Column("created_by_user_id", sa.Integer(), nullable=True))
        if can_add_fk:
            op.create_foreign_key(
                "fk_questions_created_by_users", "questions", "users",
                ["created_by_user_id"], ["id"],
            )
    if "updated_at" not in cols:
        op.add_column("questions", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    if "archived_at" not in cols:
        op.add_column("questions", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    if "derived_from_id" not in cols:
        op.add_column("questions", sa.Column("derived_from_id", sa.Integer(), nullable=True))
        if can_add_fk:
            op.create_foreign_key(
                "fk_questions_derived_from", "questions", "questions",
                ["derived_from_id"], ["id"],
            )

    # ---- 2. slos ---------------------------------------------------------------
    if not _has_table(conn, "slos"):
        op.create_table(
            "slos",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(40), nullable=False),
            sa.Column("class_level", sa.Integer(), nullable=False),
            sa.Column("subject", sa.String(60), nullable=False),
            sa.Column("chapter_no", sa.Integer(), nullable=False),
            sa.Column("text_en", sa.Text(), nullable=False),
            sa.Column("text_ur", sa.Text(), nullable=True),
            sa.Column("cognitive_level", sa.String(20), nullable=False, server_default="understanding"),
            sa.Column("source_dataset", sa.String(120), nullable=False),
            sa.Column("source_url", sa.String(500), nullable=True),
            sa.Column("license", sa.String(60), nullable=False),
            sa.Column("license_url", sa.String(500), nullable=True),
            sa.Column("attribution_text", sa.String(500), nullable=False),
            sa.Column("ingested_at", sa.String(40), nullable=False),
            sa.Column("source_type", sa.String(30), nullable=False, server_default="authored"),
            sa.Column("status", sa.String(20), nullable=False, server_default="approved"),
        )
        op.create_index("ix_slos_code", "slos", ["code"], unique=True)
        op.create_index("ix_slos_class_level", "slos", ["class_level"])
        op.create_index("ix_slos_subject", "slos", ["subject"])
        op.create_index("ix_slos_chapter_no", "slos", ["chapter_no"])
        op.create_index("ix_slos_status", "slos", ["status"])

    # ---- 3. question_slos ------------------------------------------------------
    if not _has_table(conn, "question_slos"):
        op.create_table(
            "question_slos",
            sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), primary_key=True),
            sa.Column("slo_id", sa.Integer(), sa.ForeignKey("slos.id"), primary_key=True),
        )

    # ---- 4. question_flags -----------------------------------------------------
    if not _has_table(conn, "question_flags"):
        op.create_table(
            "question_flags",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
            sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
            sa.Column("flagged_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("reason", sa.String(40), nullable=False),
            sa.Column("comment", sa.Text(), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
            sa.Column("resolution", sa.String(30), nullable=True),
            sa.Column("resolution_note", sa.Text(), nullable=True),
            sa.Column("resolved_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_question_flags_question_id", "question_flags", ["question_id"])
        op.create_index("ix_question_flags_school_id", "question_flags", ["school_id"])
        op.create_index("ix_question_flags_status", "question_flags", ["status"])


def downgrade() -> None:
    conn = op.get_bind()

    if _has_table(conn, "question_flags"):
        op.drop_table("question_flags")
    if _has_table(conn, "question_slos"):
        op.drop_table("question_slos")
    if _has_table(conn, "slos"):
        op.drop_table("slos")

    cols = _columns(conn, "questions")
    if "derived_from_id" in cols:
        op.drop_column("questions", "derived_from_id")
    if "archived_at" in cols:
        op.drop_column("questions", "archived_at")
    if "updated_at" in cols:
        op.drop_column("questions", "updated_at")
    if "created_by_user_id" in cols:
        op.drop_column("questions", "created_by_user_id")
