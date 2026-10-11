"""Package B — tag provenance, cognitive quotas, and the tagging review queue.

Revision ID: 0009_slo_tagging
Revises: 0008_takedown
Create Date: 2026-10-08

1. `question_slos.slo_source` — where a TAG came from: `board` (a board document maps
   it; none does today), `authored` (we tagged our own question), `inferred` (our
   classifier tagged someone else's question and the source does not certify it).
   Existing rows are ours, so they are backfilled to `authored`.
   Provenance of the QUESTION (source_type / tier) is a separate layer and is not
   touched. Conflating the two would hide an inference or break Section A.

2. `board_patterns.cognitive_spec` — the TOS cognitive split per section. Only the
   SLO pattern carries one today; the toggle is disabled for patterns without it.

3. `papers.cognitive_report` — what the matching did for this paper: requested vs
   delivered K/U/A per section, fallbacks, and tag sources. NULL when matching was off.

4. `slo_tag_proposals` — proposed tags waiting for human review. Proposals never
   write into `question_slos`; a commit does, and only for decided rows.

Everything is additive and nullable (or defaulted), so an existing install upgrades
in place and no paper, question or tag changes meaning as a result.
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_slo_tagging"
down_revision = "0008_takedown"
branch_labels = None
depends_on = None


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def _tables(conn) -> set:
    return set(sa.inspect(conn).get_table_names())


def upgrade() -> None:
    conn = op.get_bind()

    if "slo_source" not in _columns(conn, "question_slos"):
        op.add_column(
            "question_slos",
            sa.Column("slo_source", sa.String(20), nullable=False,
                      server_default="authored"),
        )
    conn.execute(sa.text(
        "UPDATE question_slos SET slo_source = 'authored' WHERE slo_source IS NULL"
    ))

    if "cognitive_spec" not in _columns(conn, "board_patterns"):
        op.add_column("board_patterns", sa.Column("cognitive_spec", sa.JSON(), nullable=True))

    if "cognitive_report" not in _columns(conn, "papers"):
        op.add_column("papers", sa.Column("cognitive_report", sa.JSON(), nullable=True))

    if "slo_tag_proposals" not in _tables(conn):
        op.create_table(
            "slo_tag_proposals",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"),
                      nullable=False, unique=True),
            sa.Column("pool", sa.String(12), nullable=False),
            sa.Column("slo_source", sa.String(20), nullable=False),
            sa.Column("proposed_level", sa.String(1), nullable=True),
            sa.Column("proposed_slo_id", sa.Integer(), sa.ForeignKey("slos.id"), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("basis", sa.Text(), nullable=False, server_default=""),
            sa.Column("state", sa.String(12), nullable=False, server_default="pending"),
            sa.Column("final_level", sa.String(1), nullable=True),
            sa.Column("final_slo_id", sa.Integer(), sa.ForeignKey("slos.id"), nullable=True),
            sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_slo_tag_proposals_pool", "slo_tag_proposals", ["pool"])
        op.create_index("ix_slo_tag_proposals_state", "slo_tag_proposals", ["state"])


def downgrade() -> None:
    conn = op.get_bind()
    if "slo_tag_proposals" in _tables(conn):
        op.drop_index("ix_slo_tag_proposals_state", table_name="slo_tag_proposals")
        op.drop_index("ix_slo_tag_proposals_pool", table_name="slo_tag_proposals")
        op.drop_table("slo_tag_proposals")
    with op.batch_alter_table("papers") as b:
        if "cognitive_report" in _columns(conn, "papers"):
            b.drop_column("cognitive_report")
    with op.batch_alter_table("board_patterns") as b:
        if "cognitive_spec" in _columns(conn, "board_patterns"):
            b.drop_column("cognitive_spec")
    with op.batch_alter_table("question_slos") as b:
        if "slo_source" in _columns(conn, "question_slos"):
            b.drop_column("slo_source")
