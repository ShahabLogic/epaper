"""Slice 6 — AI question generation, behind an approval gate.

Revision ID: 0007_ai_generation
Revises: 0006_paper_variants
Create Date: 2026-10-08

What this migration does:

1. `ai_generations` — one row per generation run. This is the audit record for the
   feature that most needs one: which provider, which model, which judge, what source
   text, how many were asked for, how many were produced, and **how many were rejected
   and why**. Rejections are stored, not discarded, because "I asked for ten and got
   six" is a question a teacher is entitled to have answered.

2. `questions` gains five nullable columns:
   * `ai_generation_id` — which run produced this row (FK where the dialect allows);
   * `ai_verdict` — `pass` | `weak` | `fail`, the judge's outcome;
   * `ai_verdict_notes` — the judge's words, shown verbatim in the review screen;
   * `ai_grounding` — the passage passage the item was generated from, kept so a
     reviewer can check the question against the source with their own eyes;
   * `ai_similarity` — the score against its nearest neighbour in the bank.

3. A new question status, `draft`. It is not a column change — `status` is already a
   free-form string — but it is a new *state*, and the repository is the only place
   that may interpret it. A draft:

   * does not appear in the question bank;
   * cannot be drawn by the generator;
   * is visible only through the AI review queue, to the school that generated it.

   That is the entire safety property of this slice, so it is enforced in
   `QuestionRepository.visible_to` rather than in each caller.

Everything is nullable and additive: every existing row upgrades unchanged, and no
pre-Slice-6 question can be a draft because the default remains `approved`.
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_ai_generation"
down_revision = "0006_paper_variants"
branch_labels = None
depends_on = None


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def _tables(conn) -> set:
    return set(sa.inspect(conn).get_table_names())


def upgrade() -> None:
    conn = op.get_bind()
    can_add_fk = conn.dialect.name != "sqlite"

    if "ai_generations" not in _tables(conn):
        op.create_table(
            "ai_generations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False, index=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            # who answered, and with what — never a credential
            sa.Column("provider", sa.String(40), nullable=False),
            sa.Column("model", sa.String(80), nullable=False),
            sa.Column("judge_model", sa.String(80), nullable=True),
            sa.Column("is_real_model", sa.Boolean(), nullable=False, server_default=sa.false()),
            # what it was asked to work from
            sa.Column("source_kind", sa.String(20), nullable=False),   # text | pdf | topic
            sa.Column("source_name", sa.String(200), nullable=True),
            sa.Column("source_chars", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("topic", sa.String(200), nullable=True),
            sa.Column("passage_preview", sa.Text(), nullable=True),
            # what it was asked for
            sa.Column("class_level", sa.Integer(), nullable=False),
            sa.Column("subject", sa.String(60), nullable=False),
            sa.Column("chapter_no", sa.Integer(), nullable=False),
            sa.Column("item_type", sa.String(20), nullable=False),
            sa.Column("requested_count", sa.Integer(), nullable=False),
            # what happened
            sa.Column("produced_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("kept_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("rejected", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="complete"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        )

    cols = _columns(conn, "questions")
    additions = [
        ("ai_generation_id", sa.Integer()),
        ("ai_verdict", sa.String(16)),
        ("ai_verdict_notes", sa.Text()),
        ("ai_grounding", sa.Text()),
        ("ai_similarity", sa.Float()),
    ]
    for name, type_ in additions:
        if name not in cols:
            op.add_column("questions", sa.Column(name, type_, nullable=True))

    if "ai_generation_id" not in cols and can_add_fk:
        op.create_foreign_key(
            "fk_questions_ai_generation", "questions", "ai_generations",
            ["ai_generation_id"], ["id"],
        )


def downgrade() -> None:
    conn = op.get_bind()
    cols = _columns(conn, "questions")

    if "ai_generation_id" in cols and conn.dialect.name != "sqlite":
        try:
            op.drop_constraint("fk_questions_ai_generation", "questions", type_="foreignkey")
        except Exception:
            pass

    for name in ("ai_similarity", "ai_grounding", "ai_verdict_notes", "ai_verdict", "ai_generation_id"):
        if name in cols:
            op.drop_column("questions", name)

    if "ai_generations" in _tables(conn):
        op.drop_table("ai_generations")
