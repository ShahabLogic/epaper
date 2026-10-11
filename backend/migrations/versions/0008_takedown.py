"""Slice 2.5 — the takedown mechanism.

Revision ID: 0008_takedown
Revises: 0007_ai_generation
Create Date: 2026-10-08

Four slices of documentation promised a 72-hour takedown procedure and named a purge
endpoint that was never built (risk register R-13 and R-47). This migration is the
half of that gap that lives in the schema.

1. `source_purges` — one row per takedown action: dry run, purge, reinstate. Dry runs
   are recorded too, because an unanswered request is part of the record. The table
   is append-only **in the database**: this migration installs BEFORE UPDATE and
   BEFORE DELETE triggers on it and on `audit_log`, so the rule survives a `psql`
   session, a data-fix script, or a future feature someone writes in a hurry (R-48).

2. `questions` gains four columns: `purged_at`, `purged_by`, `purge_reason`,
   `purge_requester`. This is a soft delete by design. A purged question keeps its
   row because papers already generated reference it, because the audit trail needs
   it, and because a claim that is withdrawn has to be reversible. Status and tier
   are deliberately NOT overwritten on the way out, so reinstating is an exact
   undo rather than a guess.

3. `paper_questions` gains `source_removed_at` and `purge_id`. A teacher does not
   lose their paper because a rights-holder wrote to us: the slot is marked, the
   paper survives, and the next export prints a notice where the question was.
   `purge_id` says which purge removed the slot, so reinstating one purge does not
   quietly restore a slot removed by a different one.

4. `papers` gains `last_exported_at`. A dry run has to be able to answer "has any of
   this already gone out?". A timestamp, not a counter: the question that matters is
   whether a copy left the building, and a count would imply a precision we do not
   have.

Everything is additive and nullable, so every existing row upgrades unchanged, and
nothing is purged as a side effect of upgrading.
"""
from alembic import op
import sqlalchemy as sa

from app.append_only import (
    drop_guards,
    install_guards,
)

revision = "0008_takedown"
down_revision = "0007_ai_generation"
branch_labels = None
depends_on = None

#: Tables that must only ever grow. The trigger text below is generated per table.
APPEND_ONLY = ("audit_log", "source_purges")

def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def _tables(conn) -> set:
    return set(sa.inspect(conn).get_table_names())


def _indexes(conn, table: str) -> set:
    return {i["name"] for i in sa.inspect(conn).get_indexes(table)}


def upgrade() -> None:
    conn = op.get_bind()
    can_add_fk = conn.dialect.name != "sqlite"

    if "source_purges" not in _tables(conn):
        op.create_table(
            "source_purges",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("source_id", sa.String(120), nullable=False, index=True),
            sa.Column("resolved_source_name", sa.String(200), nullable=True),
            sa.Column("action", sa.String(20), nullable=False, index=True),
            sa.Column("actor_user_id", sa.Integer(), nullable=True),
            # denormalised on purpose: a user row can be deleted, the email cannot
            sa.Column("actor_email", sa.String(200), nullable=True),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("requester", sa.String(200), nullable=True),
            sa.Column("affected_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("manifest_hash", sa.String(64), nullable=False, index=True),
            sa.Column("detail", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                      index=True),
        )

    q_cols = _columns(conn, "questions")
    for name, type_ in (
        ("purged_at", sa.DateTime(timezone=True)),
        ("purged_by", sa.Integer()),
        ("purge_reason", sa.Text()),
        ("purge_requester", sa.String(200)),
    ):
        if name not in q_cols:
            op.add_column("questions", sa.Column(name, type_, nullable=True))

    pq_cols = _columns(conn, "paper_questions")
    for name, type_ in (
        ("source_removed_at", sa.DateTime(timezone=True)),
        ("purge_id", sa.Integer()),
    ):
        if name not in pq_cols:
            op.add_column("paper_questions", sa.Column(name, type_, nullable=True))

    p_cols = _columns(conn, "papers")
    if "last_exported_at" not in p_cols:
        op.add_column("papers", sa.Column("last_exported_at",
                                          sa.DateTime(timezone=True), nullable=True))

    for table, column in (("questions", "purged_at"),
                          ("paper_questions", "source_removed_at"),
                          ("paper_questions", "purge_id")):
        index = f"ix_{table}_{column}"
        if index not in _indexes(conn, table):
            op.create_index(index, table, [column])

    if can_add_fk:
        op.create_foreign_key("fk_questions_purged_by", "questions", "users",
                              ["purged_by"], ["id"])
        op.create_foreign_key("fk_paper_questions_purge_id", "paper_questions",
                              "source_purges", ["purge_id"], ["id"])

    # One definition of the guard, shared with `app.main` so a database built by
    # create_all() is protected exactly like a database built by Alembic (R-48).
    install_guards(conn, APPEND_ONLY)


def downgrade() -> None:
    conn = op.get_bind()

    drop_guards(conn, APPEND_ONLY)

    if conn.dialect.name != "sqlite":
        for name, table in (("fk_paper_questions_purge_id", "paper_questions"),
                            ("fk_questions_purged_by", "questions")):
            try:
                op.drop_constraint(name, table, type_="foreignkey")
            except Exception:
                pass

    for table, column, index in (
        ("paper_questions", "purge_id", "ix_paper_questions_purge_id"),
        ("paper_questions", "source_removed_at", "ix_paper_questions_source_removed_at"),
        ("questions", "purged_at", "ix_questions_purged_at"),
    ):
        if index in _indexes(conn, table):
            op.drop_index(index, table_name=table)

    for table, names in (
        ("papers", ("last_exported_at",)),
        ("paper_questions", ("source_removed_at", "purge_id")),
        ("questions", ("purge_reason", "purge_requester", "purged_by", "purged_at")),
    ):
        cols = _columns(conn, table)
        for name in names:
            if name in cols:
                op.drop_column(table, name)

    if "source_purges" in _tables(conn):
        op.drop_table("source_purges")
