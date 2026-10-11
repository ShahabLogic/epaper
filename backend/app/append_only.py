"""Append-only audit tables — enforced in the DATABASE, not in the application layer.

Risk register R-48: "Audit append-only tables must have a database-level constraint
preventing UPDATE and DELETE."

Why triggers rather than discipline
-----------------------------------
`audit_log` and `source_purges` record what happened. The value of that record is
entirely the fact that it cannot be rewritten, and "the application never does it" is
not the same property: it holds only until someone runs a data-fix script, opens
`psql`, or adds a feature that tidies up old rows. A trigger holds against all three.

This module exists so there is ONE definition of the guard. `migrations/versions/
0008_takedown.py` calls it for installs that upgrade through Alembic, and
`app.main` calls it for installs built by `Base.metadata.create_all` (a fresh
development database). Two callers, one trigger, no second copy to drift.

Dialects
--------
SQLite and PostgreSQL spell "abort this write" differently, so each gets its own DDL.
Any other dialect raises: an audit table without the guard is worse than a failed
startup, because it looks protected.
"""
from __future__ import annotations

import logging

import sqlalchemy as sa

#: Tables that must only ever grow.
APPEND_ONLY_TABLES = ("audit_log", "source_purges", "paper_revisions", "duplicate_decisions")

log = logging.getLogger("app.append_only")

_PG_FUNCTION = """
CREATE OR REPLACE FUNCTION append_only_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        '% is append-only: % is not permitted (risk register R-48)',
        TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def _statements(table: str, verb: str, dialect: str) -> tuple[list[str], list[str]]:
    """Return (install_ddl, drop_ddl) for one table + one verb, in order."""
    trigger = f"trg_{table}_no_{verb}"
    if dialect == "sqlite":
        install = [
            f"DROP TRIGGER IF EXISTS {trigger}",
            "CREATE TRIGGER {t} BEFORE {v} ON {table} BEGIN "
            "SELECT RAISE(ABORT, '{table} is append-only: {v} is not permitted "
            "(risk register R-48)'); END;".format(t=trigger, v=verb.upper(), table=table),
        ]
        return install, [f"DROP TRIGGER IF EXISTS {trigger}"]

    if dialect == "postgresql":
        install = [
            f"DROP TRIGGER IF EXISTS {trigger} ON {table}",
            f"CREATE TRIGGER {trigger} BEFORE {verb.upper()} ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION append_only_guard()",
        ]
        return install, [f"DROP TRIGGER IF EXISTS {trigger} ON {table}"]

    raise RuntimeError(
        f"Cannot install append-only triggers on dialect {dialect!r}. An audit table "
        "without the guard is worse than a failed migration — add the dialect here."
    )


def install_guards(conn, tables=APPEND_ONLY_TABLES) -> None:
    """Create the BEFORE UPDATE / BEFORE DELETE triggers. Safe to call twice."""
    dialect = conn.dialect.name
    if dialect == "postgresql":
        conn.execute(sa.text(_PG_FUNCTION))
    for table in tables:
        for verb in ("update", "delete"):
            for statement in _statements(table, verb, dialect)[0]:
                conn.execute(sa.text(statement))
    log.info("append-only guard installed on %s (%s)", ", ".join(tables), dialect)


def drop_guards(conn, tables=APPEND_ONLY_TABLES) -> None:
    """Remove the triggers. Used by the migration's downgrade."""
    dialect = conn.dialect.name
    for table in tables:
        for verb in ("update", "delete"):
            for statement in _statements(table, verb, dialect)[1]:
                conn.execute(sa.text(statement))
    if dialect == "postgresql":
        # CASCADE takes the triggers with it.
        conn.execute(sa.text("DROP FUNCTION IF EXISTS append_only_guard() CASCADE"))
