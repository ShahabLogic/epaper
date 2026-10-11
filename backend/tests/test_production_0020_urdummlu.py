"""MEGA production turn Phase 1 (R-77): UrduMMLU drafts get their options from migration 0020.

Runs on a throwaway database (SQLite by default; PostgreSQL when PAPERDESK_TEST_DATABASE_URL is set).
dev.db is never opened. The conftest hash check would catch a write to it anyway.
"""
import json
import os
import sys
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
PRE_0020 = "0019_mt6_auto_open_drafts"
HEAD = "0020_urdummlu_options"


def _cfg(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = url
    return cfg


@pytest.fixture()
def url(tmp_path):
    """Each test gets its OWN database. On PostgreSQL that is a fresh database created next to the shared test
    database and dropped afterwards; the shared one (used by the app in the same session) is never touched."""
    env_url = os.getenv("PAPERDESK_TEST_DATABASE_URL")
    if env_url and env_url.startswith("postgres"):
        from sqlalchemy.engine import make_url

        base = make_url(env_url.replace("postgresql://", "postgresql+psycopg://", 1))
        name = f"pd_t0020_{uuid.uuid4().hex[:10]}"
        admin = sa.create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(sa.text(f'CREATE DATABASE "{name}"'))
        try:
            yield base.set(database=name).render_as_string(hide_password=False)
        finally:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
            with admin.connect() as c:
                c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            admin.dispose()
    else:
        yield f"sqlite:///{tmp_path / 'test_0020.db'}"
        os.environ.pop("ALEMBIC_DATABASE_URL", None)


def _scalar(url, sql, **kw):
    eng = sa.create_engine(url)
    try:
        with eng.connect() as c:
            return c.execute(sa.text(sql), kw).scalar()
    finally:
        eng.dispose()


def _rows(url, sql, **kw):
    eng = sa.create_engine(url)
    try:
        with eng.connect() as c:
            return c.execute(sa.text(sql), kw).all()
    finally:
        eng.dispose()


def _tags(url, code):
    raw = _scalar(url, "SELECT tags FROM questions WHERE code = :c", c=code)
    return json.loads(raw) if isinstance(raw, str) else (raw or {})


def test_urdummlu_drafts_have_options(url):
    cfg = _cfg(url)
    command.upgrade(cfg, HEAD)

    drafts = _rows(url, "SELECT id, code, stem_ur FROM questions "
                        "WHERE source_dataset = 'MBZUAI/UrduMMLU' AND status = 'draft'")
    assert len(drafts) == 1410
    for qid, code, _stem in drafts:
        opts = _rows(url, "SELECT label, is_correct FROM question_options WHERE question_id = :q", q=qid)
        tags = _tags(url, code)
        if tags.get("needs_review"):
            assert tags.get("needs_review_by") == "0020_urdummlu_options"
            assert tags.get("needs_review_reason")
            continue
        # Every other draft: four options A-D with exactly one correct.
        assert sorted(o[0] for o in opts) == ["A", "B", "C", "D"], code
        assert sum(1 for o in opts if o[1]) == 1, code

    # The count matches the extract: nothing matched was left behind.
    extract = json.loads((BACKEND / "migrations" / "data" / "0020_urdummlu_options.json")
                         .read_text(encoding="utf-8"))
    flagged = _scalar(url, "SELECT COUNT(*) FROM questions WHERE source_dataset = 'MBZUAI/UrduMMLU' "
                           "AND status = 'draft' AND CAST(tags AS VARCHAR) LIKE '%needs_review%'")
    assert flagged == extract["count_unmatched"]
    assert _scalar(url, "SELECT COUNT(*) FROM question_options o JOIN questions q ON q.id = o.question_id "
                        "WHERE q.source_dataset = 'MBZUAI/UrduMMLU' AND q.status = 'draft'") == 4 * len(extract["rows"])


def test_0020_downgrade_removes_only_its_options(url):
    cfg = _cfg(url)
    command.upgrade(cfg, PRE_0020)
    before = _scalar(url, "SELECT COUNT(*) FROM question_options")
    command.upgrade(cfg, HEAD)
    assert _scalar(url, "SELECT COUNT(*) FROM question_options") == before + 4 * 1410

    command.downgrade(cfg, PRE_0020)
    assert _scalar(url, "SELECT COUNT(*) FROM question_options") == before
    # rows are never deleted by the downgrade
    assert _scalar(url, "SELECT COUNT(*) FROM questions WHERE source_dataset = 'MBZUAI/UrduMMLU' "
                        "AND status = 'draft'") == 1410
    assert _scalar(url, "SELECT COUNT(*) FROM questions WHERE CAST(tags AS VARCHAR) LIKE '%0020_urdummlu_options%'") == 0

    command.upgrade(cfg, HEAD)
    assert _scalar(url, "SELECT COUNT(*) FROM question_options") == before + 4 * 1410
