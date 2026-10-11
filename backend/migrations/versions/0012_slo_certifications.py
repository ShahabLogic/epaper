"""Slice 8 — per-school certification of inferred SLO tags.

Revision ID: 0012_slo_certifications
Revises: 0011_school_created_at
Create Date: 2026-10-09

Adds `slo_certifications`: one row per (school, question, SLO). A SchoolAdmin certifies an
inferred tag for their own school; the tag's base `question_slos.slo_source` is untouched.
Additive only: no existing row changes meaning.

Why a new table rather than the columns the brief named on `question_slos`: a shared board
question is a single `question_slos` row for every school, so a certification stored there would
leak into another school's view. See app/models.py `SLOCertification`.
"""
from alembic import op
import sqlalchemy as sa

revision = "0012_slo_certifications"
down_revision = "0011_school_created_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "slo_certifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("slo_id", sa.Integer(), sa.ForeignKey("slos.id"), nullable=False),
        sa.Column("certified_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("certified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.UniqueConstraint("school_id", "question_id", "slo_id", name="uq_slo_cert_school_q_slo"),
    )
    op.create_index("ix_slo_certifications_school_id", "slo_certifications", ["school_id"])
    op.create_index("ix_slo_certifications_question_id", "slo_certifications", ["question_id"])
    op.create_index("ix_slo_certifications_slo_id", "slo_certifications", ["slo_id"])


def downgrade() -> None:
    op.drop_index("ix_slo_certifications_slo_id", table_name="slo_certifications")
    op.drop_index("ix_slo_certifications_question_id", table_name="slo_certifications")
    op.drop_index("ix_slo_certifications_school_id", table_name="slo_certifications")
    op.drop_table("slo_certifications")
