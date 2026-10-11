"""Relabel the 50 seeded UrduMMLU Tier A questions from source_type 'past_paper' to 'dataset'.

Revision ID: 0013_urdummlu_dataset_source_type
Revises: 0012_slo_certifications
Create Date: 2026-10-10

These rows are UrduMMLU MCQs (CC-BY-4.0). They are not real past papers, so the label
'past_paper' was wrong. The rule for the new vocabulary is: `dataset` for UrduMMLU rows,
`past_paper` for board papers, `model_paper` for board model papers, `textbook_extract`,
and `ai_generated`.

Data-only and reversible. Only rows with the seed codes (T1-*) and source_dataset
'MBZUAI/UrduMMLU' are touched. Nothing is deleted and no status changes.
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_urdummlu_dataset_source_type"
down_revision = "0012_slo_certifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "UPDATE questions SET source_type = 'dataset' "
        "WHERE source_dataset = 'MBZUAI/UrduMMLU' AND source_type = 'past_paper' "
        "AND tier = 'A' AND code LIKE 'T1-%'"
    ))


def downgrade() -> None:
    op.execute(sa.text(
        "UPDATE questions SET source_type = 'past_paper' "
        "WHERE source_dataset = 'MBZUAI/UrduMMLU' AND source_type = 'dataset' "
        "AND tier = 'A' AND code LIKE 'T1-%'"
    ))
