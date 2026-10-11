"""R-59 (owner, 2026-10-10): excluded upstream sources are never imported as someone else's content.

Covers: the single exclusion list and its matching; the UrduMMLU importer's skip and log; the Tier B
seed attribution; and the migration that re-tagged the existing 12 rows.
"""
import importlib.util
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import ingest_urdummlu as ing
from app.database import SessionLocal
from app.ingest_guard import EXCLUDED_UPSTREAM_SOURCES, canonical_name, excluded_names_in, is_excluded
from app.main import app
from app.models import AuditLog, Question


@pytest.fixture(scope="module", autouse=True)
def _schema():
    with TestClient(app):
        yield


def _upstream(uid: int, *, sources=None):
    return {
        "id": uid,
        "question": f"سوال {uid} {uuid.uuid4().hex}",
        "options": {"A": "پہلا", "B": "دوسرا", "C": "تیسرا", "D": "چوتھا"},
        "correct_key": "C",
        "domain": "STEM",
        "subdomain": "physics",
        "level": "SSC-I",
        "length_tier": "short",
        "source": sources or [{"name": "FBISE", "url": "https://www.fbise.edu.pk"}],
    }


def test_exclusion_list_matches_case_and_spacing_insensitively():
    assert EXCLUDED_UPSTREAM_SOURCES == ("Ustad 360",)
    for name in ("Ustad 360", "USTAD 360", "ustad 360", "Ustad360", "ustad-360"):
        assert is_excluded(name), name
    for name in ("FBISE", "BISE Multan 2025", "", None, "Ustad 3600"):
        assert not is_excluded(name), name
    assert canonical_name("USTAD 360") == "Ustad 360"


def test_import_skips_excluded_upstream_sources():
    """Owner's test: three rows, two clean and one from Ustad 360. Only two land; the skip is logged."""
    clean_a = _upstream(910001)
    clean_b = _upstream(910002)
    third = _upstream(910003, sources=[{"name": "FBISE", "url": "x"}, {"name": "Ustad 360", "url": "y"}])
    with SessionLocal() as db:
        result = ing.ingest(db, [clean_a, clean_b, third])
        assert result["added"] == 2
        assert result["skipped"]["excluded upstream source"] == 1
        assert result["skip_log"] == [{"dataset": ing.DATASET, "row_id": 910003,
                                       "upstream_source": "Ustad 360",
                                       "reason": "excluded upstream source"}]
        assert db.execute(select(Question.id).where(Question.code == "UMM-910003")).first() is None
        assert db.execute(select(Question.id).where(Question.code == "UMM-910001")).first() is not None
        log = db.execute(select(AuditLog).where(AuditLog.action == "bank.ingest_urdummlu")
                         .order_by(AuditLog.id.desc())).scalars().first()
        assert log.detail["skip_log"][0]["row_id"] == 910003


def test_excluded_list_is_case_insensitive():
    """Every spelling of the excluded source is skipped by the importer, not just the canonical one."""
    rows = [_upstream(920000 + i, sources=[{"name": n, "url": "z"}])
            for i, n in enumerate(["USTAD 360", "ustad 360", "Ustad 360", "Ustad360"])]
    with SessionLocal() as db:
        result = ing.ingest(db, rows)
    assert result["added"] == 0
    assert result["skipped"]["excluded upstream source"] == 4
    assert [s["upstream_source"] for s in result["skip_log"]] == ["Ustad 360"] * 4


def test_excluded_names_in_row_reads_every_source():
    row = _upstream(930001, sources=[{"name": "FBISE"}, {"name": "ustad 360"}])
    assert excluded_names_in(row) == ["ustad 360"]
    assert excluded_names_in(_upstream(930002)) == []


def test_tier_b_seed_never_attributes_ustad_rows_to_urdummlu():
    """Every quarantined row whose upstream is Ustad 360 is held under Ustad 360, with a note."""
    with SessionLocal() as db:
        rows = db.execute(select(Question).where(
            Question.upstream_source_name.in_(["Ustad 360", "ustad 360", "USTAD 360"]))).scalars().all()
        assert rows, "the Tier B seed should contain Ustad 360 rows"
        for q in rows:
            assert q.source_dataset == "Ustad 360", q.code
            assert q.source_note and "Ustad 360" in q.source_note, q.code
            assert q.status == "quarantined", q.code


def _load_migration():
    path = Path(__file__).resolve().parent.parent / "migrations" / "versions" / "0016_ustad_retag_source_note.py"
    spec = importlib.util.spec_from_file_location("mig0016", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ustad_retag_migration_is_idempotent_and_keeps_status():
    """Runs the migration's retag inside a transaction that is rolled back, so no test row persists.

    A persisted row would change the Tier B and licence counts that other suites assert.
    """
    mig = _load_migration()
    uid = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        q = Question(code=f"TBX-{uid}", school_id=None, class_level=9, subject=f"Rt{uid}", chapter_no=0,
                     item_type="mcq", language="ur", stem_ur=f"retag {uid}", source_dataset="MBZUAI/UrduMMLU",
                     license="CC-BY-4.0", attribution_text="t", ingested_at="t", source_type="imported",
                     status="quarantined", tier="B", upstream_source_name="Ustad 360")
        keep = Question(code=f"KEEP-{uid}", school_id=None, class_level=9, subject=f"Rt{uid}", chapter_no=0,
                        item_type="mcq", language="ur", stem_ur=f"keep {uid}", source_dataset="MBZUAI/UrduMMLU",
                        license="CC-BY-4.0", attribution_text="t", ingested_at="t", source_type="dataset",
                        status="draft", tier="A", upstream_source_name="FBISE")
        db.add_all([q, keep])
        db.flush()
        qid, kid = q.id, keep.id
        conn = db.connection()
        first = mig.retag(conn)
        second = mig.retag(conn)
        assert first >= 1
        assert second == 0                                # the second run finds nothing left to change
        row = conn.execute(text("select source_dataset, source_note, status from questions where id = :i"),
                           {"i": qid}).one()
        assert row.source_dataset == "Ustad 360"
        assert row.source_note == mig._NOTE
        assert row.status == "quarantined"                # the status is never touched
        other = conn.execute(text("select source_dataset, source_note from questions where id = :i"),
                             {"i": kid}).one()
        assert other.source_dataset == "MBZUAI/UrduMMLU"  # a genuine UrduMMLU row is untouched
        assert other.source_note is None
        db.rollback()                                     # nothing from this test is kept
    with SessionLocal() as db:
        assert db.get(Question, qid) is None
