"""Regression: a school row with no created_at made GET /api/super/schools answer 500.

Migration 0011 backfills the timestamp on such rows and leaves every other row alone.
Runs on a throwaway database only, never dev.db.
"""
import os
import sys
import tempfile
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parent.parent


def _config(db_url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = db_url
    return cfg


def test_migration_0011_backfills_null_school_timestamps_only():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    url = f"sqlite:///{tmp.name}"
    try:
        cfg = _config(url)
        command.upgrade(cfg, "0010_history_and_duplicates")
        eng = sa.create_engine(url)
        keep = "2026-10-08 17:05:52"
        with eng.begin() as conn:
            conn.execute(sa.text(
                "INSERT INTO schools (id, name, slug, is_active, enable_tier_b_pool, created_at) "
                "VALUES (901, 'Legacy School', 'legacy-901', 1, 0, NULL), "
                "(902, 'Dated School', 'dated-902', 1, 0, :k)"), {"k": keep})
        command.upgrade(cfg, "head")
        with eng.connect() as conn:
            rows = dict(conn.execute(sa.text("SELECT id, created_at FROM schools")).all())
        eng.dispose()
        assert rows[901] is not None, "the NULL timestamp must be backfilled"
        assert str(rows[902]).startswith(keep), "a row that already had a timestamp must not change"
    finally:
        os.environ.pop("ALEMBIC_DATABASE_URL", None)
        os.unlink(tmp.name)
        # keep `app` importable for the tests that follow, as test_migrations does
        for mod in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
            sys.modules.pop(mod, None)
