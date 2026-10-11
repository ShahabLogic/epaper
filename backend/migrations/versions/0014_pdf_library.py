"""PDF library tables: pdf_files and pdf_pages (Phase C).

Revision ID: 0014_pdf_library
Revises: 0013_urdummlu_dataset_source_type
Create Date: 2026-10-10

Additive only: two new tables, nothing existing is altered. Downgrade drops the two tables.
"""
from alembic import op
import sqlalchemy as sa

revision = "0014_pdf_library"
down_revision = "0013_urdummlu_dataset_source_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pdf_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("local_path", sa.Text(), nullable=False),
        sa.Column("board", sa.String(60), nullable=False),
        sa.Column("class_level", sa.Integer(), nullable=True),
        sa.Column("subject", sa.String(80), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("session", sa.String(20), nullable=True),
        sa.Column("doc_type", sa.String(30), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pages_unavailable", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("excluded_reason", sa.String(200), nullable=True),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pdf_files_sha256", "pdf_files", ["sha256"], unique=True)
    op.create_index("ix_pdf_files_board", "pdf_files", ["board"])
    op.create_index("ix_pdf_files_class_level", "pdf_files", ["class_level"])
    op.create_index("ix_pdf_files_subject", "pdf_files", ["subject"])
    op.create_index("ix_pdf_files_year", "pdf_files", ["year"])
    op.create_index("ix_pdf_files_doc_type", "pdf_files", ["doc_type"])

    op.create_table(
        "pdf_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pdf_file_id", sa.Integer(), sa.ForeignKey("pdf_files.id"), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("conf", sa.Float(), nullable=True),
        sa.Column("text_source", sa.String(20), nullable=False),
        sa.UniqueConstraint("pdf_file_id", "page_no", name="uq_pdf_page"),
    )
    op.create_index("ix_pdf_pages_pdf_file_id", "pdf_pages", ["pdf_file_id"])
    op.create_index("ix_pdf_pages_status", "pdf_pages", ["status"])


def downgrade() -> None:
    op.drop_index("ix_pdf_pages_status", table_name="pdf_pages")
    op.drop_index("ix_pdf_pages_pdf_file_id", table_name="pdf_pages")
    op.drop_table("pdf_pages")
    for col in ("doc_type", "year", "subject", "class_level", "board"):
        op.drop_index(f"ix_pdf_files_{col}", table_name="pdf_files")
    op.drop_index("ix_pdf_files_sha256", table_name="pdf_files")
    op.drop_table("pdf_files")
