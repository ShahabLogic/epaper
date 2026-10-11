"""MEGA-TURN #5 (R-59): stop folding Ustad 360 rows into the UrduMMLU count.

Revision ID: 0016_ustad_retag_source_note
Revises: 0015_topic_and_saved_searches
Create Date: 2026-10-10

Adds `questions.source_note` (nullable) and re-tags the quarantined Tier B rows whose upstream
source is Ustad 360 but which were written with `source_dataset='MBZUAI/UrduMMLU'`.

* `source_dataset` becomes 'Ustad 360' (the canonical upstream), so the UrduMMLU count no longer
  includes them and the Ustad 360 count does.
* `status` is NOT changed: the rows stay quarantined, hidden from the bank and from every paper.
* Nothing is deleted. A takedown still removes them in one call (purge by source).
* `license` is left as it was; the owner has not decided what it should say for these rows (R-59).

The match is done in SQL on the stored name, normalised the same way as `app/ingest_guard.py`
(case, spaces and hyphens ignored). The list is copied here on purpose: a migration must not
import application code that may change later.
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_ustad_retag_source_note"
down_revision = "0015_topic_and_saved_searches"
branch_labels = None
depends_on = None

_UPSTREAM_KEY = "ustad360"
_CANONICAL = "Ustad 360"
_UMM = "MBZUAI/UrduMMLU"
_NOTE = "Upstream: Ustad 360 (commercial, excluded from public counting)."


def retag(conn) -> int:
    """Re-tag the Ustad rows. Returns the number of rows changed. Idempotent."""
    result = conn.execute(
        sa.text(
            "UPDATE questions SET source_dataset = :canon, source_note = :note "
            "WHERE source_dataset = :umm "
            "AND lower(replace(replace(coalesce(upstream_source_name, ''), ' ', ''), '-', '')) = :key"
        ),
        {"canon": _CANONICAL, "note": _NOTE, "umm": _UMM, "key": _UPSTREAM_KEY},
    )
    return int(result.rowcount or 0)


def upgrade() -> None:
    op.add_column("questions", sa.Column("source_note", sa.String(300), nullable=True))
    retag(op.get_bind())


def downgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE questions SET source_dataset = :umm, source_note = NULL "
            "WHERE source_dataset = :canon AND source_note = :note"
        ),
        {"umm": _UMM, "canon": _CANONICAL, "note": _NOTE},
    )
    op.drop_column("questions", "source_note")
