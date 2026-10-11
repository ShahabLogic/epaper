"""Backfill schools.created_at where a row was inserted without a timestamp.

Revision ID: 0011_school_created_at
Revises: 0010_history_and_duplicates
Create Date: 2026-10-09

Found in the final-coding verification: the super admin's school list answered 500 because the
`Demo School` row in the development database had `created_at = NULL`, and `SchoolOut` requires
a datetime. The current seed and the model default both set the timestamp, so only rows written
before that default are affected.

The backfill is the only data change here. It touches rows whose `created_at IS NULL` and
nothing else, and it stamps the time of this migration so the value is honest about when it was
recorded. Downgrade cannot restore NULLs, so it is a no-op.
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_school_created_at"
down_revision = "0010_history_and_duplicates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE schools SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
    )


def downgrade() -> None:
    # A NULL timestamp is not a state worth restoring; leaving the backfilled value is safe.
    pass
