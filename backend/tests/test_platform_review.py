"""R-53 (owner, 2026-10-10): the platform review queue for GLOBAL drafts (school_id IS NULL).

Covers: who can reach it; that it lists only global drafts; the class gate (an unassigned draft
cannot be approved, the class must be set first); per-question actions and their audit rows;
the shared bulk-approve rule with spot-check holdback; and the monthly audit CSV.
"""
import csv
import io
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD, TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, Question, User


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


def _draft(*, school_id, subject, class_level=9, source_type="dataset", source_dataset="test/platform-r53",
           batch="b1", source_note=None):
    with SessionLocal() as db:
        q = Question(
            code=f"PR{uuid.uuid4().hex[:10]}", school_id=school_id, class_level=class_level, subject=subject,
            # `short`, not `mcq`: an MCQ without options would break the seeded exactly-one-correct check
            chapter_no=0, item_type="short", language="ur", marks=1, stem_ur=f"سوال {uuid.uuid4().hex}",
            status="draft", tier="A", source_dataset=source_dataset, license="CC-BY-4.0",
            attribution_text="test", ingested_at=batch, source_type=source_type, source_note=source_note,
        )
        db.add(q)
        db.commit()
        return q.id


def _subject():
    return f"PR{uuid.uuid4().hex[:8]}"


def _school_of_teacher() -> int:
    with SessionLocal() as db:
        return db.execute(select(User.school_id).where(User.email == TEACHER_EMAIL)).scalar_one()


def _status(qid):
    with SessionLocal() as db:
        return db.get(Question, qid).status


def _audit_rows(action, qid=None):
    with SessionLocal() as db:
        rows = db.execute(select(AuditLog).where(AuditLog.action == action)).scalars().all()
        return [r for r in rows if qid is None or r.entity_id == str(qid)]


def test_school_members_cannot_reach_the_platform_queue(client, teacher):
    assert client.get("/api/super/review/summary", headers=teacher).status_code == 403
    assert client.get("/api/super/review/queue", headers=teacher).status_code == 403
    assert client.get("/api/super/review/export-audit?month=2026-10", headers=teacher).status_code == 403


def test_queue_lists_only_global_drafts_and_school_drafts_are_404(client, platform):
    subj = _subject()
    global_id = _draft(school_id=None, subject=subj)
    school_id = _draft(school_id=_school_of_teacher(), subject=subj)
    r = client.get(f"/api/super/review/queue?subject={subj}", headers=platform)
    assert r.status_code == 200, r.text
    ids = [i["id"] for i in r.json()["items"]]
    assert ids == [global_id]
    # another school's (or any school's) draft is not disclosed: 404, never 403
    assert client.post(f"/api/super/review/{school_id}/approve", json={}, headers=platform).status_code == 404
    assert client.get(f"/api/super/review/{school_id}", headers=platform).status_code == 404
    assert _status(school_id) == "draft"


def test_unassigned_model_papers_require_class_before_approval(client, platform):
    """Owner's test: an unassigned model paper is refused, then approved once its class is set."""
    subj = _subject()
    qid = _draft(school_id=None, subject=subj, class_level=0, source_type="model_paper",
                 source_dataset="BIEK model paper", source_note="Class level unknown — header does not specify Part I or Part II.")
    listed = client.get(f"/api/super/review/queue?subject={subj}&unassigned=true", headers=platform).json()["items"]
    assert listed and listed[0]["unassigned"] is True
    assert listed[0]["flag"] == "Class unknown — assign before approval."
    assert listed[0]["source_note"].startswith("Class level unknown")

    r = client.post(f"/api/super/review/{qid}/approve", json={}, headers=platform)
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "Assign a class level before approval"
    assert _status(qid) == "draft"

    r = client.post(f"/api/super/review/{qid}/approve", json={"class_level": 11}, headers=platform)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["class_level"] == 11
    assert _status(qid) == "approved"
    rows = _audit_rows("platform.review.approve", qid)
    assert rows and rows[-1].detail["scope"] == "platform" and rows[-1].detail["class_before"] == 0


def test_set_class_endpoint_then_approve(client, platform):
    subj = _subject()
    qid = _draft(school_id=None, subject=subj, class_level=0, source_type="model_paper")
    assert client.patch(f"/api/super/review/{qid}/class", json={"class_level": 12}, headers=platform).status_code == 200
    assert client.post(f"/api/super/review/{qid}/approve", json={}, headers=platform).status_code == 200
    assert _audit_rows("platform.review.class_set", qid)


def test_reject_archives_with_reason_and_is_audited(client, platform):
    qid = _draft(school_id=None, subject=_subject())
    assert client.post(f"/api/super/review/{qid}/reject", json={"reason": "no"}, headers=platform).status_code == 422
    r = client.post(f"/api/super/review/{qid}/reject", json={"reason": "wrong answer key"}, headers=platform)
    assert r.status_code == 200 and r.json()["status"] == "archived"
    with SessionLocal() as db:
        assert db.get(Question, qid).archived_at is not None      # archived, not deleted
    row = _audit_rows("platform.review.reject", qid)[-1]
    assert row.detail["scope"] == "platform"
    assert row.detail["reason"] == "wrong answer key"
    assert (row.detail["old_status"], row.detail["new_status"]) == ("draft", "archived")


def test_skip_changes_nothing_and_is_recorded(client, platform):
    qid = _draft(school_id=None, subject=_subject())
    r = client.post(f"/api/super/review/{qid}/skip", headers=platform)
    assert r.status_code == 200 and r.json() == {"id": qid, "status": "draft", "skipped": True}
    assert _status(qid) == "draft"
    assert _audit_rows("platform.review.skip", qid)


def test_platform_bulk_approve_holds_back_a_spot_check_sample(client, platform):
    src = f"test/platform-bulk-{uuid.uuid4().hex[:6]}"
    ids = [_draft(school_id=None, subject=_subject(), source_dataset=src) for _ in range(5)]
    body = {"source_dataset": src, "spot_check_threshold": 3}
    r = client.post("/api/super/review/bulk/approve", json=body, headers=platform)
    assert r.status_code == 422, "a batch of 5 at threshold 3 needs a sample"
    r = client.post("/api/super/review/bulk/approve",
                    json={**body, "spot_check_n": 2, "seed": 7}, headers=platform)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["approved_count"] == 3 and out["held_count"] == 2
    held = out["held_ids"]
    assert all(_status(i) == "draft" for i in held)
    assert sum(_status(i) == "approved" for i in ids) == 3
    row = _audit_rows("platform.review.bulk_approve")[-1]
    assert row.detail["scope"] == "platform" and sorted(row.detail["held_ids"]) == sorted(held)


def test_bulk_approve_refuses_no_filter_and_never_takes_unassigned(client, platform):
    assert client.post("/api/super/review/bulk/approve", json={}, headers=platform).status_code == 422
    src = f"test/platform-unassigned-{uuid.uuid4().hex[:6]}"
    _draft(school_id=None, subject=_subject(), class_level=0, source_type="model_paper", source_dataset=src)
    r = client.post("/api/super/review/bulk/approve", json={"source_dataset": src}, headers=platform)
    assert r.status_code == 200, r.text
    assert r.json()["approved_count"] == 0 and r.json()["unassigned_not_approved"] == 1


def test_summary_counts_match_the_database(client, platform):
    with SessionLocal() as db:
        n = db.execute(select(Question.id).where(Question.school_id.is_(None), Question.status == "draft")).all()
    r = client.get("/api/super/review/summary", headers=platform)
    assert r.status_code == 200
    assert r.json()["pending"] == len(n)
    assert set(r.json()) >= {"pending", "unassigned", "by_source_dataset", "by_source_type"}


def test_monthly_audit_export_is_csv_and_only_platform_actions(client, platform):
    qid = _draft(school_id=None, subject=_subject())
    client.post(f"/api/super/review/{qid}/skip", headers=platform)
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    r = client.get(f"/api/super/review/export-audit?month={month}", headers=platform)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][:4] == ["created_at_utc", "actor_email", "action", "entity"]
    actions = {row[2] for row in rows[1:]}
    assert actions and all(a.startswith("platform.review.") for a in actions)
    assert "platform.review.skip" in actions
    assert int(r.headers["X-Row-Count"]) == len(rows) - 1
    assert client.get("/api/super/review/export-audit?month=2026-13", headers=platform).status_code == 422


def test_super_admin_cannot_approve_a_school_draft(client, platform):
    """R-53: SuperAdmin is read-only on school-scoped content. No route may approve it."""
    qid = _draft(school_id=_school_of_teacher(), subject=_subject(), source_type="past_paper",
                 source_dataset="test/platform-r53-school")
    # the platform queue does not show it
    assert client.post(f"/api/super/review/{qid}/approve", headers=platform).status_code == 404
    # the school approve route refuses SuperAdmin (it has no school scope)
    r = client.post(f"/api/ai/drafts/{qid}/approve", headers=platform)
    assert r.status_code in (403, 404), r.text
    assert _status(qid) == "draft"
    assert _audit_rows("approve", qid) == []
