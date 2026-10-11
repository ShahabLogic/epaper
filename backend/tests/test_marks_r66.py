"""R-66: marks come from the governing pattern, the mark-values endpoint is live, and a mismatch
blocks approval until it is overridden with a reason.

Every write goes to the throwaway test database (conftest.py). Nothing here touches dev.db.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import marks_guard
from app.config import SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD, TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import Question, User


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def platform(client):
    r = client.post("/api/auth/login", json={"email": SUPER_ADMIN_EMAIL, "password": SUPER_ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Rows these tests create. They are ARCHIVED at teardown, never deleted, so the shared test database
# keeps the counts that other modules (test_slice1: 50 Physics MCQ, 137 bank rows) depend on.
_CREATED: list[int] = []


@pytest.fixture(autouse=True)
def _archive_rows_this_test_created():
    yield
    from datetime import datetime, timezone

    with SessionLocal() as db:
        for qid in _CREATED:
            q = db.get(Question, qid)
            if q is not None and q.status != "archived":
                q.status = "archived"
                q.archived_at = datetime.now(timezone.utc)
        db.commit()
    _CREATED.clear()


def _school_id() -> int:
    with SessionLocal() as db:
        return db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalar_one().school_id


def _insert(*, school_id, subject, class_level=9, item_type="short", marks=1, status="draft",
            source_type="ai", chapter_no=1) -> int:
    with SessionLocal() as db:
        q = Question(
            code=f"MK{uuid.uuid4().hex[:10]}", school_id=school_id, class_level=class_level,
            subject=subject, chapter_no=chapter_no, item_type=item_type, language="en", marks=marks,
            stem_en=f"stem {uuid.uuid4().hex[:8]}", answer_en="a", status=status, tier="C",
            source_dataset="test/r66", license="CC-BY-4.0", attribution_text="test",
            ingested_at="2026-10-10T00:00:00", source_type=source_type,
        )
        db.add(q)
        db.flush()
        qid = q.id
        db.commit()
        _CREATED.append(qid)
        return qid


def test_pattern_spec_is_read_from_json_not_constants():
    """The governing pattern is current + default. Superseded patterns are never used."""
    assert marks_guard.governing_pattern(9, "Physics")["code"] == "PB-BISE-C9-PHY"
    assert marks_guard.expected_marks(9, "Physics", "mcq") == 1
    assert marks_guard.expected_marks(9, "Physics", "short") == 2
    assert marks_guard.expected_marks(9, "Physics", "long") == 9
    # no pattern covers Class 10 Physics, so nothing can be checked there
    assert marks_guard.expected_marks(10, "Physics", "short") is None


def test_mark_values_endpoint_returns_distinct(client, teacher):
    """GET /api/questions/mark-values: sorted, distinct, and it follows the bank as it grows."""
    school = _school_id()
    before = client.get("/api/questions/mark-values", headers=teacher)
    assert before.status_code == 200, before.text
    values = before.json()
    assert values == sorted(set(values)), "must be sorted and distinct"

    # 47 is not used by any seeded row, so it is absent until a bank row carries it.
    assert 47 not in values
    _insert(school_id=school, subject=f"Sub{uuid.uuid4().hex[:6]}", class_level=12, item_type="long",
            marks=47, status="approved", source_type="authored")
    after = client.get("/api/questions/mark-values", headers=teacher).json()
    assert 47 in after
    assert after == sorted(set(after))
    assert len(after) == len(set(after))


def test_mark_values_is_scoped_to_the_visible_bank(client, teacher):
    """A draft (not in the bank) must not add its marks to the filter choices."""
    school = _school_id()
    _insert(school_id=school, subject=f"Hidden{uuid.uuid4().hex[:6]}", class_level=12,
            item_type="long", marks=41, status="draft")
    assert 41 not in client.get("/api/questions/mark-values", headers=teacher).json()


def test_mark_mismatch_blocks_approval_until_overridden(client, teacher):
    """A class 9 Physics short item with 1 mark (pattern says 2) cannot be approved until it has
    an override reason. The reason is stored and the item is then approved."""
    school = _school_id()
    qid = _insert(school_id=school, subject="Physics", class_level=9, item_type="short", marks=1)

    blocked = client.post(f"/api/ai/drafts/{qid}/approve", headers=teacher)
    assert blocked.status_code == 409, blocked.text
    assert "marks mismatch" in blocked.json()["detail"]
    assert "PB-BISE-C9-PHY" in blocked.json()["detail"]
    with SessionLocal() as db:
        q = db.get(Question, qid)
        assert q.status == "draft" and q.marks_check == "mismatch"

    overridden = client.post(f"/api/ai/drafts/{qid}/approve", headers=teacher,
                             json={"marks_override_reason": "Teacher confirmed a 1-mark short item."})
    assert overridden.status_code == 200, overridden.text
    with SessionLocal() as db:
        q = db.get(Question, qid)
        assert q.status == "approved"
        assert q.marks_check == "overridden"
        assert q.marks_override_reason == "Teacher confirmed a 1-mark short item."
        assert q.marks == 1   # the override does not silently change the marks


def test_mark_mismatch_also_blocks_school_create_and_platform_approve(client, teacher, platform):
    """Creating a question lands it approved, so it is gated the same way. Platform approval too."""
    body = {"class_level": 9, "subject": "Physics", "chapter_no": 1, "item_type": "long",
            "marks": 4, "stem_en": f"long {uuid.uuid4().hex[:6]}", "answer_en": "x"}
    refused = client.post("/api/questions", headers=teacher, json=body)
    assert refused.status_code == 409, refused.text
    accepted = client.post("/api/questions", headers=teacher,
                           json={**body, "marks_override_reason": "Board-style 4-mark long item."})
    assert accepted.status_code == 201, accepted.text
    _CREATED.append(accepted.json()["id"])

    # platform: a global draft with mismatched marks cannot be approved until overridden
    with SessionLocal() as db:
        g = Question(code=f"PG{uuid.uuid4().hex[:10]}", school_id=None, class_level=9, subject="Physics",
                     chapter_no=2, item_type="short", language="en", marks=1, stem_en="g", status="draft",
                     tier="C", source_dataset="test/r66-platform", license="CC-BY-4.0",
                     attribution_text="t", ingested_at="2026-10-10T00:00:00", source_type="dataset")
        db.add(g)
        db.flush()
        gid = g.id
        db.commit()
    _CREATED.append(gid)
    r = client.post(f"/api/super/review/{gid}/approve", headers=platform, json={})
    assert r.status_code == 409, r.text
    r = client.post(f"/api/super/review/{gid}/approve", headers=platform,
                    json={"marks_override_reason": "Mark scheme confirms 1 mark."})
    assert r.status_code == 200, r.text


def test_guard_helper_is_the_single_rule():
    """assert_approvable is the only rule: no reason blocks, a reason passes and is stored."""
    class Row:
        class_level, subject, item_type, marks = 9, "Physics", "long", 1
        marks_override_reason = None
        marks_check = None
        code = "T"

    row = Row()
    with pytest.raises(Exception) as exc:
        marks_guard.assert_approvable(row, None)
    assert getattr(exc.value, "status_code", None) == 409
    marks_guard.assert_approvable(row, "  documented exception  ")
    assert row.marks_override_reason == "documented exception"
    assert row.marks_check == "overridden"
