"""Phase F: review queue, bulk approve with spot-check, bulk reject, audit trail."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, Question, User


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _drafts(n: int, batch: str, source_type: str = "dataset", board: str = "BISE Multan"):
    """n draft questions in the teacher's school, all stamped with one batch value."""
    with SessionLocal() as db:
        teacher_row = db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalar_one()
        ids = []
        for i in range(n):
            q = Question(
                code=f"RV{uuid.uuid4().hex[:10]}", school_id=teacher_row.school_id, class_level=9,
                subject=f"Rev{uuid.uuid4().hex[:8]}", chapter_no=99, item_type="short", language="ur", marks=1,
                stem_ur=f"جائزہ {i} {uuid.uuid4().hex[:6]}", status="draft", tier="C",
                source_dataset="test/phase-f", license="CC-BY-4.0", attribution_text="test",
                ingested_at=batch, source_type=source_type, board=board, year=2025,
            )
            db.add(q)
            db.flush()
            ids.append(q.id)
        db.commit()
        return ids


def test_bulk_approve_with_spot_check_preserves_unreviewed(client, teacher):
    batch = f"batch-{uuid.uuid4().hex}"
    ids = _drafts(12, batch)
    before = len(client.get("/api/review/queue", params={"batch": batch, "page_size": 100},
                            headers=teacher).json()["items"])
    assert before == 12
    # a batch of 12 with threshold 10 must keep a sample back: spot_check_n=0 is refused
    refused = client.post("/api/review/bulk/approve", headers=teacher,
                          json={"batch": batch, "spot_check_n": 0, "spot_check_threshold": 10})
    assert refused.status_code == 422
    r = client.post("/api/review/bulk/approve", headers=teacher,
                    json={"batch": batch, "spot_check_n": 3, "spot_check_threshold": 10, "seed": 42})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["approved_count"] == 9 and body["held_count"] == 3
    held = set(body["held_ids"])
    assert held <= set(ids)
    with SessionLocal() as db:
        rows = {q.id: q for q in db.execute(select(Question).where(Question.id.in_(ids))).scalars()}
        assert all(rows[i].status == "draft" for i in held)                  # sampled items stay unreviewed
        assert all(rows[i].status == "approved" for i in ids if i not in held)
        audit = db.execute(select(AuditLog).where(AuditLog.action == "review.bulk_approve")
                           .order_by(AuditLog.id.desc())).scalars().first()
        assert audit.detail["count_approved"] == 9 and audit.detail["count_held"] == 3
        assert sorted(audit.detail["held_ids"]) == sorted(held)
        assert audit.detail["filter"]["batch"] == batch and audit.detail["seed"] == 42
        assert audit.actor_email == TEACHER_EMAIL and audit.created_at is not None
    # the held sample is still in the queue, and the approved nine are not
    left = client.get("/api/review/queue", params={"batch": batch, "page_size": 100}, headers=teacher).json()
    assert {x["id"] for x in left["items"]} == held


def test_bulk_reject_archives_and_audits(client, teacher):
    batch = f"batch-{uuid.uuid4().hex}"
    ids = _drafts(4, batch, source_type="ai_generated", board="BIEK")
    # no filter at all is refused
    assert client.post("/api/review/bulk/reject", headers=teacher,
                       json={"reason": "wrong batch"}).status_code == 422
    r = client.post("/api/review/bulk/reject", headers=teacher,
                    json={"batch": batch, "reason": "generation was off-syllabus"})
    assert r.status_code == 200 and r.json()["rejected_count"] == 4
    with SessionLocal() as db:
        rows = db.execute(select(Question).where(Question.id.in_(ids))).scalars().all()
        assert len(rows) == 4                                              # soft: rows still exist
        assert all(q.status == "archived" and q.archived_at is not None for q in rows)
        audit = db.execute(select(AuditLog).where(AuditLog.action == "review.bulk_reject")
                           .order_by(AuditLog.id.desc())).scalars().first()
        assert audit.detail["count_rejected"] == 4 and audit.detail["reason"] == "generation was off-syllabus"


def test_review_queue_is_paged_25_per_page(client, teacher):
    batch = f"batch-{uuid.uuid4().hex}"
    _drafts(27, batch)
    p1 = client.get("/api/review/queue", params={"batch": batch}, headers=teacher).json()
    p2 = client.get("/api/review/queue", params={"batch": batch, "page": 2}, headers=teacher).json()
    assert p1["total"] == 27 and p1["pages"] == 2 and p1["page_size"] == 25
    assert len(p1["items"]) == 25 and len(p2["items"]) == 2
    assert not ({x["id"] for x in p1["items"]} & {x["id"] for x in p2["items"]})


def test_bulk_approve_requires_a_filter(client, teacher):
    """With no filter, a bulk approve would touch every draft in the school. It is refused."""
    batch = f"batch-{uuid.uuid4().hex}"
    ids = _drafts(2, batch)
    r = client.post("/api/review/bulk/approve", headers=teacher,
                    json={"spot_check_n": 0, "spot_check_threshold": 20})
    assert r.status_code == 422
    with SessionLocal() as db:
        rows = db.execute(select(Question).where(Question.id.in_(ids))).scalars().all()
        assert all(q.status == "draft" for q in rows)                  # nothing was approved
