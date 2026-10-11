"""MEGA production turn Phases 2 and 3 (R-76, R-80): class policy, bulk class assign, curriculum filter.

Runs against the throwaway test database (conftest.py). Every test creates its own uniquely named drafts
so nothing collides with the seeded data. No test writes to dev.db.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD, TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, Question


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def platform(client):
    return _login(client, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


def _draft(*, class_level=0, tags=None, status="draft", source_dataset=None, subject=None, source_type="dataset"):
    with SessionLocal() as db:
        q = Question(
            code=f"PP{uuid.uuid4().hex[:10]}", school_id=None, class_level=class_level,
            subject=subject or f"PP{uuid.uuid4().hex[:8]}", chapter_no=0, item_type="short", language="ur",
            marks=1, stem_ur=f"سوال {uuid.uuid4().hex}", status=status, tier="A",
            source_dataset=source_dataset or f"test/prod-{uuid.uuid4().hex[:8]}", license="CC-BY-4.0",
            attribution_text="test", ingested_at="prod-test", source_type=source_type, tags=tags,
        )
        db.add(q)
        db.commit()
        return q.id


def _row(qid):
    with SessionLocal() as db:
        q = db.get(Question, qid)
        return {"status": q.status, "class_level": q.class_level, "tags": q.tags or {}}


def _audits(action, entity_id=None):
    with SessionLocal() as db:
        rows = db.execute(select(AuditLog).where(AuditLog.action == action)).scalars().all()
        return [r for r in rows if entity_id is None or r.entity_id == entity_id]


def test_bulk_class_assign_writes_audit_row(client, platform, teacher):
    subject = f"PP{uuid.uuid4().hex[:8]}"
    a = _draft(subject=subject)                                                  # eligible
    b = _draft(subject=subject)                                                  # eligible
    primary = _draft(subject=subject, tags={"pool": "primary", "grade_range": "1-8"})   # policy hold
    passage = _draft(subject=subject, tags={"needs_passage": "yes"})                  # policy hold
    approved = _draft(subject=subject, status="approved")                              # not a draft
    ids = [a, b, primary, passage, approved]

    # a school member never reaches the platform action
    assert client.post("/api/super/review/bulk/assign-class", headers=teacher,
                       json={"class_level": 9, "question_ids": ids}).status_code == 403
    # no selection and no filter is refused, and writes nothing
    assert client.post("/api/super/review/bulk/assign-class", headers=platform,
                       json={"class_level": 9}).status_code == 422

    r = client.post("/api/super/review/bulk/assign-class", headers=platform,
                    json={"class_level": 9, "question_ids": ids, "reason": "Class 9 batch, owner review"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["assigned_count"] == 2
    assert out["skipped_by_class_policy"] == {"primary": 1, "needs_passage": 1}
    assert out["not_eligible_requested"] == 1

    assert _row(a)["class_level"] == 9 and _row(b)["class_level"] == 9
    assert _row(primary)["class_level"] == 0 and _row(primary)["status"] == "draft"
    assert _row(passage)["class_level"] == 0 and _row(passage)["status"] == "draft"
    assert _row(approved)["status"] == "approved" and _row(approved)["class_level"] == 0

    # exactly one audit row for this call, naming the assigned ids and the skips
    rows = [r for r in _audits("platform.review.bulk_class_assign") if sorted(r.detail["assigned_ids"]) == sorted([a, b])]
    assert len(rows) == 1
    detail = rows[0].detail
    assert detail["scope"] == "platform" and detail["class_after"] == 9 and detail["count_assigned"] == 2
    assert detail["reason"] == "Class 9 batch, owner review"
    assert detail["skipped_by_class_policy"] == {"primary": 1, "needs_passage": 1}
    assert rows[0].actor_email == SUPER_ADMIN_EMAIL

    # the assigned rows can now be approved one at a time (the class gate is satisfied)
    assert client.post(f"/api/super/review/{a}/approve", headers=platform, json={}).status_code == 200
    # the policy holds still refuse approval
    assert client.post(f"/api/super/review/{primary}/approve", headers=platform, json={}).status_code == 409
    assert client.post(f"/api/super/review/{passage}/approve", headers=platform, json={}).status_code == 409


def test_non_pakistani_curriculum_filter_excludes_mmlu(client, platform):
    src = f"test/adaption-{uuid.uuid4().hex[:8]}"
    us = [_draft(source_dataset=src, tags={"curriculum_scope": "us-benchmark",
                                           "curriculum_note": "imported — non-Pakistani curriculum"})
          for _ in range(2)]
    pk = _draft(source_dataset=src, tags={"grade_range": "1-8"})
    prim = _draft(source_dataset=src, tags={"pool": "primary"})

    # default: the us-benchmark rows are hidden
    body = client.get("/api/super/review/queue", headers=platform,
                      params={"source_dataset": src, "page_size": 100}).json()
    ids = {i["id"] for i in body["items"]}
    assert body["total"] == 2 and ids == {pk, prim}
    # switched off: they are listed, and marked with their policy
    body = client.get("/api/super/review/queue", headers=platform,
                      params={"source_dataset": src, "page_size": 100, "exclude_non_pakistani": "false"}).json()
    assert body["total"] == 4
    assert {i["id"]: i["policy"] for i in body["items"]}[us[0]] == "us_benchmark"

    # the Primary (ungraded) tab shows only the primary pool
    body = client.get("/api/super/review/queue", headers=platform,
                      params={"source_dataset": src, "pool": "primary"}).json()
    assert [i["id"] for i in body["items"]] == [prim]

    # approving a us-benchmark row needs a reason; with one, it is approved and the reason is audited
    assert client.post(f"/api/super/review/{us[0]}/approve", headers=platform,
                       json={"class_level": 10}).status_code == 400
    r = client.post(f"/api/super/review/{us[0]}/approve", headers=platform,
                    json={"class_level": 10, "curriculum_reason": "Reviewer checked: item is a valid general-science item"})
    assert r.status_code == 200, r.text
    assert _row(us[0])["status"] == "approved"
    assert _audits("platform.review.approve", str(us[0]))[0].detail["curriculum_reason"].startswith("Reviewer")

    # bulk approve never takes a us-benchmark row, and reports how many it held back
    rb = client.post("/api/super/review/bulk/approve", headers=platform,
                     json={"source_dataset": src, "class_level": None, "spot_check_n": 0})
    assert rb.status_code == 200, rb.text
    assert rb.json()["held_by_class_policy"]["us_benchmark"] == 1
    assert _row(us[1])["status"] == "draft"

    # the summary carries the policy counts for the tabs (global, not filtered)
    summary = client.get("/api/super/review/summary", headers=platform).json()
    assert summary["policy"]["us_benchmark"] >= 1 and summary["policy"]["primary"] >= 1
    assert summary["policy"]["needs_passage"] >= 0
