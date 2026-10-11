"""MEGA-TURN #5 R-66: marks guard columns, and alignment of Class 9 Physics marks to the governing pattern.

Revision ID: 0018_marks_guard_and_alignment
Revises: 0017_mt5_urdummlu_drafts
Create Date: 2026-10-10

1. Adds `questions.marks_check`, `questions.marks_override_reason`, `questions.marks_original`.
   `marks_check` = mismatch | overridden | no_pattern | NULL. A `mismatch` row cannot be approved
   until someone overrides it with a reason (app/marks_guard.py).

2. Aligns existing rows to the GOVERNING pattern for Class 9 Physics: PB-BISE-C9-PHY (scheme_status
   'current', is_default). That is 12 MCQ x 1 + 15 short x 2 + 2 long x 9 = 60 marks.
   The superseded PB-BISE-C9-PHY-SLO (65 marks, 1/4/7) is NOT used: its own note says it does not
   govern a current exam. The values are written here as a snapshot, so this migration does not
   depend on application code that may change.
   Rows that change keep their old value in `marks_original`, so the downgrade restores them exactly.
   Only status approved/draft rows change. Archived and quarantined rows are not touched.
"""
import sqlalchemy as sa
from alembic import op

revision = "0018_marks_guard_and_alignment"
down_revision = "0017_mt5_urdummlu_drafts"
branch_labels = None
depends_on = None

# (item_type, marks) under PB-BISE-C9-PHY, class 9 Physics. Snapshot of seed_data/patterns.json.
_ALIGN = (("mcq", 1), ("short", 2), ("long", 9))


def upgrade() -> None:
    op.add_column("questions", sa.Column("marks_check", sa.String(20), nullable=True))
    op.add_column("questions", sa.Column("marks_override_reason", sa.Text(), nullable=True))
    op.add_column("questions", sa.Column("marks_original", sa.Integer(), nullable=True))
    conn = op.get_bind()
    changed = 0
    for item_type, want in _ALIGN:
        res = conn.execute(sa.text(
            "UPDATE questions SET marks_original = marks, marks = :want "
            "WHERE class_level = 9 AND subject = 'Physics' AND item_type = :it "
            "AND marks <> :want AND status IN ('approved', 'draft') AND marks_original IS NULL"),
            {"want": want, "it": item_type})
        changed += int(res.rowcount or 0)
    print(f"[0018] aligned {changed} Class 9 Physics rows to PB-BISE-C9-PHY")


def downgrade() -> None:
    conn = op.get_bind()
    res = conn.execute(sa.text(
        "UPDATE questions SET marks = marks_original, marks_original = NULL "
        "WHERE marks_original IS NOT NULL"))
    print(f"[0018 downgrade] restored marks on {int(res.rowcount or 0)} rows")
    with op.batch_alter_table("questions") as batch:
        batch.drop_column("marks_original")
        batch.drop_column("marks_override_reason")
        batch.drop_column("marks_check")
