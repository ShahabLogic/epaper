"""Tier B question pool + real board sub-question baskets.

Revision ID: 0003_tier_b_pool
Revises: 0002_slice2_multitenancy
Create Date: 2026-10-07

What this migration does:

1. `schools` gains the Tier B consent state: `enable_tier_b_pool` (default OFF),
   `tier_b_disclaimer_version`, `tier_b_accepted_at`.
2. `tier_b_consents` — one row per acceptance of the versioned liability disclaimer
   (user_id, school_id, timestamp, ip, user_agent, disclaimer_version).
3. `tier_b_usage` — one row per Tier B question used on a generated paper.
4. `papers` gains `tier_b_enabled` / `contains_tier_b` (the state at generation time).
5. `pattern_baskets` — the printed sub-questions of a real board paper (Q.2 … Q.7)
   with their own chapter scope and attempt rule, replacing the single
   "attempt N of M" figure per section.
6. `board_patterns.mcq_chapter_quotas` — the published per-chapter MCQ split.
7. `paper_questions.block_label` / `block_sort` — which printed sub-question an item
   belongs to.

Everything added here is nullable or defaulted, so an existing Slice 2 database
upgrades in place; Tier B stays OFF for every school because the default is False.
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_tier_b_pool"
down_revision = "0002_slice2_multitenancy"
branch_labels = None
depends_on = None


def _has_table(conn, name: str) -> bool:
    return name in sa.inspect(conn).get_table_names()


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()

    # ---- 1. schools: Tier B consent state --------------------------------------
    cols = _columns(conn, "schools")
    if "enable_tier_b_pool" not in cols:
        op.add_column(
            "schools",
            sa.Column("enable_tier_b_pool", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "tier_b_disclaimer_version" not in cols:
        op.add_column("schools", sa.Column("tier_b_disclaimer_version", sa.String(20), nullable=True))
    if "tier_b_accepted_at" not in cols:
        op.add_column("schools", sa.Column("tier_b_accepted_at", sa.DateTime(timezone=True), nullable=True))

    # ---- 2. tier_b_consents ----------------------------------------------------
    if not _has_table(conn, "tier_b_consents"):
        op.create_table(
            "tier_b_consents",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("disclaimer_version", sa.String(20), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ip_address", sa.String(64), nullable=True),
            sa.Column("user_agent", sa.String(300), nullable=True),
        )
        op.create_index("ix_tier_b_consents_school_id", "tier_b_consents", ["school_id"])

    # ---- 3. tier_b_usage -------------------------------------------------------
    if not _has_table(conn, "tier_b_usage"):
        op.create_table(
            "tier_b_usage",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
            sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_tier_b_usage_school_id", "tier_b_usage", ["school_id"])
        op.create_index("ix_tier_b_usage_question_id", "tier_b_usage", ["question_id"])
        op.create_index("ix_tier_b_usage_paper_id", "tier_b_usage", ["paper_id"])

    # ---- 4. papers: the Tier B state at generation time ------------------------
    cols = _columns(conn, "papers")
    if "tier_b_enabled" not in cols:
        op.add_column(
            "papers",
            sa.Column("tier_b_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "contains_tier_b" not in cols:
        op.add_column(
            "papers",
            sa.Column("contains_tier_b", sa.Boolean(), nullable=False, server_default=sa.false()),
        )

    # ---- 5. pattern_baskets ----------------------------------------------------
    if not _has_table(conn, "pattern_baskets"):
        op.create_table(
            "pattern_baskets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "pattern_section_id",
                sa.Integer(),
                sa.ForeignKey("pattern_sections.id"),
                nullable=False,
            ),
            sa.Column("label", sa.String(20), nullable=False),
            sa.Column("chapter_ids", sa.JSON(), nullable=True),
            sa.Column("chapter_quotas", sa.JSON(), nullable=True),
            sa.Column("items_to_set", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("items_to_attempt", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        )
        op.create_index(
            "ix_pattern_baskets_pattern_section_id", "pattern_baskets", ["pattern_section_id"]
        )

    # ---- 6. board_patterns.mcq_chapter_quotas ----------------------------------
    if "mcq_chapter_quotas" not in _columns(conn, "board_patterns"):
        op.add_column("board_patterns", sa.Column("mcq_chapter_quotas", sa.JSON(), nullable=True))

    # ---- 7. paper_questions: printed sub-question ------------------------------
    cols = _columns(conn, "paper_questions")
    if "block_label" not in cols:
        op.add_column("paper_questions", sa.Column("block_label", sa.String(20), nullable=True))
    if "block_sort" not in cols:
        op.add_column(
            "paper_questions",
            sa.Column("block_sort", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    conn = op.get_bind()

    cols = _columns(conn, "paper_questions")
    if "block_sort" in cols:
        op.drop_column("paper_questions", "block_sort")
    if "block_label" in cols:
        op.drop_column("paper_questions", "block_label")

    if "mcq_chapter_quotas" in _columns(conn, "board_patterns"):
        op.drop_column("board_patterns", "mcq_chapter_quotas")

    if _has_table(conn, "pattern_baskets"):
        op.drop_table("pattern_baskets")

    cols = _columns(conn, "papers")
    if "contains_tier_b" in cols:
        op.drop_column("papers", "contains_tier_b")
    if "tier_b_enabled" in cols:
        op.drop_column("papers", "tier_b_enabled")

    if _has_table(conn, "tier_b_usage"):
        op.drop_table("tier_b_usage")
    if _has_table(conn, "tier_b_consents"):
        op.drop_table("tier_b_consents")

    cols = _columns(conn, "schools")
    if "tier_b_accepted_at" in cols:
        op.drop_column("schools", "tier_b_accepted_at")
    if "tier_b_disclaimer_version" in cols:
        op.drop_column("schools", "tier_b_disclaimer_version")
    if "enable_tier_b_pool" in cols:
        op.drop_column("schools", "enable_tier_b_pool")
