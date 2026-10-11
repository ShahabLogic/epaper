"""D-17: changing a question's subject must never leave an SLO tag from the old subject.

Refuse with 409 and list the stale tags. Drop them only on explicit confirmation, and audit the
drop. The bug was reachable through the API only: the editor has no subject field.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import (
    SCHOOL_ADMIN_EMAIL,
    SCHOOL_ADMIN_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import get_db  # bound at import: the same session the routers use
from app.main import app
from app.models import AuditLog

MCQ_OPTIONS = [
    {"label": "A", "text": "2 N", "is_correct": False},
    {"label": "B", "text": "6 N", "is_correct": False},
    {"label": "C", "text": "8 N", "is_correct": True},
    {"label": "D", "text": "10 N", "is_correct": False},
]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _payload(**overrides):
    body = {
        "class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq",
        "difficulty": "medium", "bloom_level": 3, "marks": 1,
        "stem_en": "D-17 probe: a body of mass 4 kg accelerates at 2 m/s². Which force acts?",
        "answer_en": "8 N", "options": MCQ_OPTIONS, "slo_ids": [],
    }
    body.update(overrides)
    return body


def _find(client, headers, qid, subject="Physics"):
    rows = client.get(f"/api/questions?class_level=9&subject={subject}&chapter_no=3&item_type=mcq&limit=1000",
                      headers=headers).json()
    return next(q for q in rows if q["id"] == qid)


def test_stale_slo_tags_refuse_then_drop_via_confirm(client):
    teacher = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    principal = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    slo = client.get("/api/questions/slos?class_level=9&subject=Physics&chapter_no=3",
                     headers=teacher).json()[0]
    r = client.post("/api/questions", headers=teacher, json=_payload(slo_ids=[slo["id"]]))
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    assert r.json()["slo_codes"] == [slo["code"]]

    # 1. The change is refused, and the stale tag is named.
    refused = client.patch(f"/api/questions/{qid}", headers=teacher, json={"subject": "Chemistry"})
    assert refused.status_code == 409, refused.text
    detail = refused.json()["detail"]
    assert detail["stale_slo_codes"] == [slo["code"]]
    assert detail["stale_for_subject"] == "Physics"
    assert "drop_stale_slos=true" in detail["message"]

    # 2. Nothing changed: the question is still Physics and still carries the tag.
    still = _find(client, teacher, qid)
    assert still["subject"] == "Physics"
    assert still["slo_codes"] == [slo["code"]]

    # 3. Confirmed: the change goes through, the tag is dropped, and the drop is audited.
    ok = client.patch(f"/api/questions/{qid}", headers=teacher,
                      json={"subject": "Chemistry", "drop_stale_slos": True})
    assert ok.status_code == 200, ok.text
    after = _find(client, teacher, qid, subject="Chemistry")
    assert after["subject"] == "Chemistry"
    assert after["slo_codes"] == []
    audit = client.get("/api/admin/audit?limit=500", headers=principal)
    assert audit.status_code == 200
    drops = [row for row in audit.json() if row["action"] == "question.slo_tags_dropped"]
    assert drops and drops[0]["entity_id"] == after["code"]
    # The audit API omits detail, so read the dropped codes from the row itself.
    # Read through the same get_db the routers use. test_migrations re-imports app.database
    # against its own temporary DB, so a late `from app.database import SessionLocal` could
    # point at the wrong database.
    gen = get_db()
    db = next(gen)
    try:
        row = db.get(AuditLog, drops[0]["id"])
        assert row is not None, "the drop audit row must be in the database the API wrote to"
        assert row.detail["codes"] == [slo["code"]]
        assert row.detail["from_subject"] == "Physics" and row.detail["to_subject"] == "Chemistry"
    finally:
        gen.close()


def test_subject_change_without_tags_needs_no_confirmation(client):
    teacher = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    r = client.post("/api/questions", headers=teacher,
                    json=_payload(stem_en="D-17 untagged probe: which force acts on a 4 kg body?"))
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    ok = client.patch(f"/api/questions/{qid}", headers=teacher, json={"subject": "Chemistry"})
    assert ok.status_code == 200, ok.text
    assert _find(client, teacher, qid, subject="Chemistry")["slo_codes"] == []


def test_same_subject_edit_is_not_blocked_by_tags(client):
    teacher = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    slo = client.get("/api/questions/slos?class_level=9&subject=Physics&chapter_no=3",
                     headers=teacher).json()[0]
    r = client.post("/api/questions", headers=teacher, json=_payload(
        slo_ids=[slo["id"]], stem_en="D-17 same-subject probe: a 4 kg body, what force?"))
    assert r.status_code == 201, r.text
    ok = client.patch(f"/api/questions/{r.json()['id']}", headers=teacher,
                      json={"stem_en": "D-17 same-subject probe, reworded: a 4 kg body, what force?"})
    assert ok.status_code == 200, ok.text
