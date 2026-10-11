"""R-59/BIEK (owner, 2026-10-10): a model paper with no class in its header is UNASSIGNED, never guessed.

Uses the real manifest and the real OCR text for a3cd2a04 (BIEK Mathematics, 2026). The selection
logic is what is tested here; the write path needs a scratch database and is covered by the dry run.
"""
import sys
from pathlib import Path

import pytest
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import extract_past_papers as ep  # noqa: E402

BIEK_SHA = "a3cd2a04"


def _row(sha_prefix):
    return next(r for r in ep.load_manifest(ep.MANIFEST) if r["sha256"].startswith(sha_prefix))


def test_unassigned_model_paper_is_selected_as_class_zero_with_flag():
    row = dict(_row(BIEK_SHA))
    row["class"] = None                       # no class in the header
    selected, skipped = ep.select_papers([row], sha_filter=[], subject=None, class_level=None, limit=None)
    assert len(selected) == 1 and not skipped
    p = selected[0]
    assert p["unassigned"] is True
    assert p["class_level"] == ep.UNASSIGNED_CLASS == 0
    assert ep.UNASSIGNED_CLASS not in (9, 10, 11, 12)   # the review gate reads anything else as unassigned
    assert ep.UNASSIGNED_NOTE == "Class level unknown — assign before approval."


def test_class_from_the_manifest_is_not_flagged_unassigned():
    row = dict(_row(BIEK_SHA))
    row["class"] = 11
    selected, _ = ep.select_papers([row], sha_filter=[], subject=None, class_level=None, limit=None)
    assert selected[0]["unassigned"] is False
    assert selected[0]["class_level"] == 11


def test_explicit_class_flag_is_not_flagged_unassigned():
    row = dict(_row(BIEK_SHA))
    row["class"] = None
    selected, _ = ep.select_papers([row], sha_filter=[], subject=None, class_level=12, limit=None)
    assert selected[0]["unassigned"] is False and selected[0]["class_level"] == 12


def test_unidentified_subject_is_still_skipped_not_guessed():
    """c0930349 is a multi-subject BIEK booklet: no single subject can be named, so it is skipped, not guessed."""
    row = dict(_row("c0930349"))
    row["subject"] = None
    row["class"] = None
    selected, skipped = ep.select_papers([row], sha_filter=[], subject=None, class_level=None, limit=None)
    assert selected == []
    assert skipped and skipped[0]["reason"] == "subject not identified"


@pytest.fixture(scope="module")
def booted():
    """Starts the app once so the schema and the seeded users exist (the CLI looks the actor up)."""
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


def test_write_path_stores_unassigned_draft_on_platform_with_note(booted, monkeypatch, tmp_path):
    """The CLI write path: the generator is replaced by a fake that returns one draft. Everything after it
    is the real CLI code: the draft is moved to school_id None, class 0, with the source_note."""
    import os
    import uuid
    from types import SimpleNamespace

    from app.ai import pipeline
    from app.config import TEACHER_EMAIL
    from app.database import SessionLocal
    from app.models import Question

    assert os.getenv("DATABASE_URL", "").endswith(".db") and not os.getenv("DATABASE_URL", "").endswith("dev.db")
    code = f"UNASSIGNED-{uuid.uuid4().hex[:10]}"

    def fake_run_generation(db, *, scope, req):
        assert req.class_level == ep.UNASSIGNED_CLASS           # the sentinel reaches the generator
        q = Question(code=code, school_id=scope.school_id, class_level=req.class_level, subject=req.subject,
                     chapter_no=0, item_type="short", language="ur", marks=1, stem_ur="x",
                     status="draft", tier="A", source_dataset="test/unassigned-write", license="CC-BY-4.0",
                     attribution_text="test", ingested_at="test", source_type="model_paper")
        db.add(q)
        db.flush()
        return SimpleNamespace(drafts=[q], rejected=[])

    monkeypatch.setattr(pipeline, "run_generation", fake_run_generation)
    rc = ep.main(["--sha", BIEK_SHA, "--write", "--actor-email", TEACHER_EMAIL, "--item-type", "short",
                  "--count", "1", "--evidence-dir", str(tmp_path)])
    assert rc == 0
    with SessionLocal() as db:
        q = db.execute(select(Question).where(Question.code == code)).scalar_one()
        assert q.school_id is None
        assert q.class_level == ep.UNASSIGNED_CLASS
        assert q.source_note == ep.UNASSIGNED_NOTE
        assert q.status == "draft"                              # never approved by the extraction
