"""Phase A: UrduMMLU Tier A ingestion (MEGA-TURN #5).

Round trip: upstream row -> draft Question with provenance and options -> read back.
"""
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import ingest_urdummlu as ing
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, Question, SloTagProposal


@pytest.fixture(scope="module", autouse=True)
def _schema():
    # Starting the app runs the schema setup the other suites rely on.
    with TestClient(app):
        yield


def _upstream(uid: int, *, subdomain="physics", level="SSC-I", sources=None, stem=None):
    return {
        "id": uid,
        "question": stem or f"سوال نمبر {uid} {uuid.uuid4().hex}",
        "options": {"A": "پہلا", "B": "دوسرا", "C": "تیسرا", "D": "چوتھا"},
        "correct_key": "C",
        "domain": "STEM",
        "subdomain": subdomain,
        "level": level,
        "length_tier": "short",
        "source": sources or [{"name": "FBISE", "url": "https://www.fbise.edu.pk"}],
    }


def test_urdummlu_ingestion_round_trip():
    stem = f"اس سوال کا منفرد متن {uuid.uuid4().hex}"
    rows = [
        _upstream(900001, stem=stem),
        _upstream(900002, subdomain="chemistry", level="HSSC-II",
                  sources=[{"name": "BISE Multan 2025", "url": "https://www.bisemultan.edu.pk"}]),
    ]
    with SessionLocal() as db:
        result = ing.ingest(db, rows)
    assert result["added"] == 2 and result["skipped"] == {}

    with SessionLocal() as db:
        q = db.execute(select(Question).where(Question.code == "UMM-900001")).scalar_one()
        assert q.stem_ur == stem
        assert (q.class_level, q.subject, q.item_type, q.marks, q.language) == (9, "Physics", "mcq", 1, "ur")
        assert q.answer_ur == "تیسرا"                       # the text of option C
        assert q.status == "draft" and q.tier == "A"       # waits in review, never approved on arrival
        assert q.source_type == "dataset"
        assert q.source_dataset == "MBZUAI/UrduMMLU"
        assert q.license == "CC-BY-4.0"
        assert q.license_url == "https://creativecommons.org/licenses/by/4.0/"
        assert q.attribution_text == "Source: MBZUAI/UrduMMLU (CC-BY-4.0) · Original: FBISE"
        assert q.source_url == "https://huggingface.co/datasets/MBZUAI/UrduMMLU"
        assert q.upstream_source_name == "FBISE" and q.board == "FBISE"
        assert q.chapter_no == 0 and q.year is None
        opts = sorted(q.options, key=lambda o: o.sort_order)
        assert [o.label for o in opts] == ["A", "B", "C", "D"]
        assert [o.is_correct for o in opts] == [False, False, True, False]

        q2 = db.execute(select(Question).where(Question.code == "UMM-900002")).scalar_one()
        assert (q2.class_level, q2.subject, q2.board, q2.year) == (12, "Chemistry", "BISE Multan", 2025)

        audit = db.execute(select(AuditLog).where(AuditLog.action == "bank.ingest_urdummlu")
                           .order_by(AuditLog.id.desc())).scalars().first()
        assert audit is not None and audit.detail["added"] == 2 and audit.detail["status"] == "draft"


def test_urdummlu_reingest_is_idempotent_and_skips_known_stems():
    stem = f"دوبارہ آنے والا سوال {uuid.uuid4().hex}"
    rows = [_upstream(900011, stem=stem)]
    with SessionLocal() as db:
        assert ing.ingest(db, rows)["added"] == 1
    with SessionLocal() as db:
        again = ing.ingest(db, rows)
    assert again["added"] == 0
    assert again["skipped"] == {"duplicate stem": 1}


def test_urdummlu_selection_excludes_third_party_and_non_school_rows():
    third_party = _upstream(900021, sources=[{"name": "FBISE", "url": "x"},
                                             {"name": "Ustad 360", "url": "y"}])
    assert ing.is_board_sourced(third_party) is False
    professional = _upstream(900022, subdomain="professional studies")
    assert ing.to_fields(professional, ing._now()) is None
    bad_options = _upstream(900023)
    bad_options["options"] = {"A": "a", "B": "b", "C": "c"}
    assert ing.to_fields(bad_options, ing._now()) is None


def test_urdummlu_drafts_get_no_slo_proposals():
    from app.slo_tagging import propose
    rows = [_upstream(900031)]
    with SessionLocal() as db:
        ing.ingest(db, rows)
        new_id = db.execute(select(Question.id).where(Question.code == "UMM-900031")).scalar_one()
        propose(db)
        assert db.execute(select(SloTagProposal).where(SloTagProposal.question_id == new_id)).first() is None


@pytest.mark.skipif(not Path("../data/raw/urdummlu_full.json").exists(), reason="upstream file not in workspace")
def test_urdummlu_real_selection_counts():
    rows, info = ing.load_selection(Path("../data/raw/urdummlu_full.json"),
                                    Path("../data/processed/urdummlu_tier_a_board_sourced.csv"))
    assert info == {"csv_rows": 1691, "csv_rows_with_third_party_source": 48, "board_only_rows": 1643}
    usable = [r for r in rows if ing.to_fields(r, ing._now()) is not None]
    assert len(usable) == 1460
