"""Slice 1 baseline — the schema as it stood before multi-tenancy.

Revision ID: 0001_slice1_baseline
Revises:
Create Date: 2026-10-07

This revision exists so a database created by Slice 1 can be upgraded in place by
0002 instead of being thrown away. It writes the schema exactly as Slice 1 shipped
it: a single `schools` row holding the school name, a `teachers` table, and content
tables (questions, patterns, papers) with no `school_id` on questions or patterns.
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_slice1_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schools",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False, server_default="Demo School"),
        sa.Column("enable_tier_b_pool", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "teachers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("email", sa.String(200), nullable=False, unique=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("hashed_password", sa.String(300), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="teacher"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_teachers_email", "teachers", ["email"])

    op.create_table(
        "questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("class_level", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(60), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False),
        sa.Column("item_type", sa.String(20), nullable=False),
        sa.Column("language", sa.String(8), nullable=False, server_default="en"),
        sa.Column("difficulty", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("bloom_level", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("marks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("stem_en", sa.Text(), nullable=True),
        sa.Column("stem_ur", sa.Text(), nullable=True),
        sa.Column("answer_en", sa.Text(), nullable=True),
        sa.Column("answer_ur", sa.Text(), nullable=True),
        sa.Column("source_dataset", sa.String(120), nullable=False),
        sa.Column("source_url", sa.String(500), nullable=True),
        sa.Column("license", sa.String(60), nullable=False),
        sa.Column("license_url", sa.String(500), nullable=True),
        sa.Column("attribution_text", sa.String(500), nullable=False),
        sa.Column("ingested_at", sa.String(40), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("tier", sa.String(2), nullable=False, server_default="C"),
        sa.Column("upstream_source_name", sa.String(200), nullable=True),
        sa.Column("upstream_source_url", sa.String(500), nullable=True),
        sa.Column("board", sa.String(60), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "question_options",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("label", sa.String(2), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "board_patterns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(60), nullable=False, unique=True),
        sa.Column("board", sa.String(60), nullable=False),
        sa.Column("class_level", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(60), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("total_marks", sa.Integer(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="150"),
        sa.Column("practical_marks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(40), nullable=False, server_default="provisional"),
        sa.Column("source_url", sa.String(500), nullable=True),
        sa.Column("verification_note", sa.Text(), nullable=True),
        sa.Column("extra_source_urls", sa.JSON(), nullable=True),
        sa.Column("chapter_weightage_pct", sa.JSON(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("mcq_chapter_quotas", sa.JSON(), nullable=True),
    )

    op.create_table(
        "pattern_sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pattern_id", sa.Integer(), sa.ForeignKey("board_patterns.id"), nullable=False),
        sa.Column("code", sa.String(4), nullable=False),
        sa.Column("title_en", sa.String(200), nullable=False),
        sa.Column("item_type", sa.String(20), nullable=False),
        sa.Column("section_marks", sa.Integer(), nullable=False),
        sa.Column("items_to_set", sa.Integer(), nullable=False),
        sa.Column("items_to_attempt", sa.Integer(), nullable=False),
        sa.Column("marks_per_item", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("instruction_en", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "pattern_baskets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pattern_section_id", sa.Integer(), sa.ForeignKey("pattern_sections.id"), nullable=False),
        sa.Column("label", sa.String(20), nullable=False),
        sa.Column("chapter_ids", sa.JSON(), nullable=True),
        sa.Column("chapter_quotas", sa.JSON(), nullable=True),
        sa.Column("items_to_set", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items_to_attempt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "papers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(30), nullable=False, unique=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("teachers.id"), nullable=False),
        sa.Column("pattern_id", sa.Integer(), sa.ForeignKey("board_patterns.id"), nullable=False),
        sa.Column("title_en", sa.String(250), nullable=False),
        sa.Column("title_ur", sa.String(250), nullable=True),
        sa.Column("class_level", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(60), nullable=False),
        sa.Column("session_label", sa.String(80), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("total_marks", sa.Integer(), nullable=False),
        sa.Column("school_name", sa.String(200), nullable=False),
        sa.Column("watermark_text", sa.String(120), nullable=True),
        sa.Column("show_answer_key", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("shuffle_seed", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "paper_sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id"), nullable=False),
        sa.Column("code", sa.String(4), nullable=False),
        sa.Column("title_en", sa.String(200), nullable=False),
        sa.Column("instruction_en", sa.Text(), nullable=True),
        sa.Column("items_to_attempt", sa.Integer(), nullable=False),
        sa.Column("marks_per_item", sa.Integer(), nullable=False),
        sa.Column("section_marks", sa.Integer(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "paper_questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("paper_section_id", sa.Integer(), sa.ForeignKey("paper_sections.id"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("marks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("block_label", sa.String(20), nullable=True),
        sa.Column("block_sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("block_attempt", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    for table in (
        "paper_questions", "paper_sections", "papers", "pattern_baskets",
        "pattern_sections", "board_patterns", "question_options", "questions",
        "teachers", "schools",
    ):
        op.drop_table(table)
