"""MEGA-TURN #5 migrations 0017 (drafts) and 0018 (marks guard + alignment).

Runs on a throwaway SQLite file. dev.db is never opened (conftest.py guards it too).
Round trip: 0016 -> head -> downgrade -> downgrade -> head, checking the data at each step.
"""
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
DATA = BACKEND / "migrations" / "data" / "0017_mt5_drafts.json"
DATA_0019 = BACKEND / "migrations" / "data" / "0019_mt6_auto_drafts.json"
#: This round trip predates migration 0020 (MEGA production turn Phase 1). Its own test is in
#: test_production_0020_urdummlu.py, so this test stops at 0019.
PRE_0020 = "0019_mt6_auto_open_drafts"
MT6_0019_EXPECTED = len(json.loads(DATA_0019.read_text(encoding="utf-8"))["rows"])   # 8,073 (MT6 autonomous)


def _config(db_url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = db_url
    return cfg


@pytest.fixture()
def db_path():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    previous = os.environ.get("DATABASE_URL")
    yield tmp.name
    os.environ.pop("ALEMBIC_DATABASE_URL", None)
    if previous is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = previous
    for mod in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    try:
        os.unlink(tmp.name)
    except OSError:
        pass


def doc_rows():
    return json.loads(DATA.read_text(encoding="utf-8"))["rows"]


def _q(path, sql, args=()):
    c = sqlite3.connect(path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _seed_pre_0017(path):
    """One approved Class 9 Physics short item with the old 1 mark, inserted at revision 0016."""
    c = sqlite3.connect(path)
    c.execute(
        "INSERT INTO questions (code, class_level, subject, chapter_no, item_type, language, difficulty, "
        "bloom_level, marks, stem_en, source_dataset, license, attribution_text, ingested_at, source_type, "
        "status, tier, usage_count) VALUES ('SEED-PHY-SHORT', 9, 'Physics', 1, 'short', 'en', 'medium', 1, 1, "
        "'seed stem', 'Authored content (this project)', 'original', 'seed', '2026-10-10', 'authored', "
        "'approved', 'C', 0)")
    c.commit()
    c.close()


def test_0017_0018_round_trip_preserves_data(db_path):
    url = f"sqlite:///{db_path}"
    cfg = _config(url)
    command.upgrade(cfg, "0016_ustad_retag_source_note")
    _seed_pre_0017(db_path)
    expected = len(json.loads(DATA.read_text(encoding="utf-8"))["rows"])
    assert expected == 1431

    # upgrade to head (0017, 0018, 0019): 1,431 MT5 drafts plus the MT6 open-licence drafts (0019),
    # and the seeded short item is aligned 1 -> 2
    command.upgrade(cfg, PRE_0020)
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE status='draft' AND school_id IS NULL")[0][0] == expected + MT6_0019_EXPECTED
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE source_note LIKE 'MT5-0017%'")[0][0] == expected
    assert _q(db_path, "SELECT marks, marks_original FROM questions WHERE code='SEED-PHY-SHORT'") == [(2, 1)]
    # provenance and the global rule survived the copy
    umm = _q(db_path, "SELECT COUNT(*) FROM questions WHERE source_note LIKE 'MT5-0017%' "
                      "AND source_dataset='MBZUAI/UrduMMLU' AND license='CC-BY-4.0' "
                      "AND license_url IS NOT NULL AND source_url IS NOT NULL AND school_id IS NULL")[0][0]
    assert umm == sum(1 for r in doc_rows() if r["source_dataset"] == "MBZUAI/UrduMMLU")
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE source_note LIKE 'MT5-0017%' "
                       "AND (source_url IS NULL OR source_dataset IS NULL)")[0][0] == 0

    # downgrade 0019: archive the MT6 marker drafts only. The 1,431 MT5 drafts stay drafts.
    command.downgrade(cfg, "-1")
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE source_note LIKE 'MT6-0019%' AND status='archived'")[0][0] == MT6_0019_EXPECTED
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE status='draft' AND school_id IS NULL")[0][0] == expected

    # downgrade 0018: marks restored exactly; the guard columns are gone
    command.downgrade(cfg, "-1")
    assert _q(db_path, "SELECT marks FROM questions WHERE code='SEED-PHY-SHORT'") == [(1,)]
    cols = [r[1] for r in sqlite3.connect(db_path).execute("PRAGMA table_info(questions)")]
    assert "marks_check" not in cols and "marks_original" not in cols

    # downgrade 0017: archive, never delete. The row count does not change.
    total_before = _q(db_path, "SELECT COUNT(*) FROM questions")[0][0]
    command.downgrade(cfg, "-1")
    assert _q(db_path, "SELECT COUNT(*) FROM questions")[0][0] == total_before
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE source_note LIKE 'MT5-0017%' "
                       "AND status='archived'")[0][0] == expected

    # upgrade again: the same end state (drafts restored, nothing duplicated)
    command.upgrade(cfg, PRE_0020)
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE status='draft' AND school_id IS NULL")[0][0] == expected + MT6_0019_EXPECTED
    assert _q(db_path, "SELECT COUNT(*) FROM questions")[0][0] == total_before
    assert _q(db_path, "SELECT marks FROM questions WHERE code='SEED-PHY-SHORT'") == [(2,)]


def test_0017_skips_duplicates_of_existing_approved_stems(db_path):
    """A draft whose stem already exists in an approved row is skipped, and the skip is counted."""
    url = f"sqlite:///{db_path}"
    cfg = _config(url)
    command.upgrade(cfg, "0016_ustad_retag_source_note")
    doc = json.loads(DATA.read_text(encoding="utf-8"))
    first = doc["rows"][0]   # a UrduMMLU row: its stem is in stem_ur, stem_en is NULL
    assert first["stem_en"] is None and first["stem_ur"]
    c = sqlite3.connect(db_path)
    c.execute(
        "INSERT INTO questions (code, class_level, subject, chapter_no, item_type, language, difficulty, "
        "bloom_level, marks, stem_ur, source_dataset, license, attribution_text, ingested_at, source_type, "
        "status, tier, usage_count) VALUES ('EXISTING-APPROVED', ?, ?, 1, 'mcq', 'ur', 'medium', 1, 1, ?, "
        "'MBZUAI/UrduMMLU', 'CC-BY-4.0', 'x', '2026-10-10', 'dataset', 'approved', 'A', 0)",
        (first["class_level"], first["subject"], first["stem_ur"]))
    c.commit()
    c.close()
    command.upgrade(cfg, "head")
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE code=?", (first["code"],))[0][0] == 0
    assert _q(db_path, "SELECT COUNT(*) FROM questions WHERE source_note LIKE 'MT5-0017%'")[0][0] == len(doc["rows"]) - 1
