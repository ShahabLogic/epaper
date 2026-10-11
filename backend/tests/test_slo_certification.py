"""Slice 8 — a SchoolAdmin certifies an inferred SLO tag for their own school.

Runs on the temporary test database only (conftest.py). Inferred tags do not exist in the
live bank yet (no tag decisions have been committed), so each test inserts one into the test DB.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.cognitive import MatchPolicy, build_report, disclosure, load_tags
from app.config import (
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    SCHOOL_ADMIN_EMAIL,
    SCHOOL_ADMIN_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import get_db
from app.main import app
from app.models import SLO, AuditLog, Question, SLOCertification, question_slos


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _db():
    gen = get_db()
    return next(gen), gen


def _inferred_tag(chapter_no: int = 3, source: str = "inferred"):
    """Insert one INFERRED tag on a shared (global) Physics 9 question nobody has tagged yet.

    Returns (question_id, question_code, slo_code). The shared question is what makes the
    scope test meaningful: one row in question_slos is visible to every school.
    """
    db, gen = _db()
    try:
        tagged = select(question_slos.c.question_id)
        q = db.execute(
            select(Question).where(
                Question.school_id.is_(None), Question.status == "approved",
                Question.class_level == 9, Question.subject == "Physics",
                Question.chapter_no == chapter_no, Question.item_type == "mcq",
                Question.id.not_in(tagged),
            ).order_by(Question.id)
        ).scalars().first()
        assert q is not None, "the seed has an untagged shared Physics MCQ in chapter 3"
        slo = db.execute(select(SLO).where(
            SLO.class_level == 9, SLO.subject == "Physics", SLO.chapter_no == chapter_no
        ).order_by(SLO.code)).scalars().first()
        db.execute(question_slos.insert().values(
            question_id=q.id, slo_id=slo.id, slo_source=source))
        db.commit()
        return q.id, q.code, slo.code
    finally:
        gen.close()


def _source_for(client, headers, qid, code):
    body = client.get(f"/api/questions/{qid}/slos", headers=headers)
    assert body.status_code == 200, body.text
    return next(t for t in body.json()["tags"] if t["code"] == code)


def test_school_admin_can_certify_inferred_slo(client):
    admin = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    qid, qcode, slo_code = _inferred_tag()
    before = _source_for(client, admin, qid, slo_code)
    assert before["source"] == "inferred" and before["certifiable"] is True

    r = client.post(f"/api/questions/{qid}/slos/{slo_code}/certify", headers=admin)
    assert r.status_code == 200, r.text
    after = _source_for(client, admin, qid, slo_code)
    assert after["source"] == "school_certified"
    assert after["base_source"] == "inferred", "the stored tag is unchanged"
    assert after["certified"] is True and after["certified_by"] and after["certified_at"]

    # Shown on the bank page too, so the badge reads green there.
    listed = client.get("/api/questions?class_level=9&subject=Physics&limit=1000", headers=admin).json()
    row = next(q for q in listed if q["id"] == qid)
    tag = next(t for t in row["slo_tags"] if t["code"] == slo_code)
    assert tag["source"] == "school_certified" and tag["base_source"] == "inferred"

    # Audited.
    db, gen = _db()
    try:
        rows = db.execute(select(AuditLog).where(AuditLog.action == "slo.certified",
                                                 AuditLog.entity_id == qcode)).scalars().all()
        assert rows, "certification must write an audit row"
    finally:
        gen.close()


def test_certification_is_school_scoped(client):
    """School A's certification changes School A's view only. School B still sees inferred."""
    admin_a = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    teacher_b = _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)
    qid, _qcode, slo_code = _inferred_tag(chapter_no=4)

    assert client.post(f"/api/questions/{qid}/slos/{slo_code}/certify", headers=admin_a).status_code == 200
    assert _source_for(client, admin_a, qid, slo_code)["source"] == "school_certified"

    seen_by_b = _source_for(client, teacher_b, qid, slo_code)
    assert seen_by_b["source"] == "inferred", "school B must not see school A's certification"
    assert seen_by_b["certified"] is False

    db, gen = _db()
    try:
        # the stored tag is shared: its provenance is untouched
        base = db.execute(select(question_slos.c.slo_source).where(
            question_slos.c.question_id == qid)).scalar_one()
        assert base == "inferred"
    finally:
        gen.close()


def test_decertify_reverses_to_original_source(client):
    admin = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    qid, _qcode, slo_code = _inferred_tag(chapter_no=5)
    assert client.post(f"/api/questions/{qid}/slos/{slo_code}/certify", headers=admin).status_code == 200

    r = client.post(f"/api/questions/{qid}/slos/{slo_code}/decertify", headers=admin)
    assert r.status_code == 200, r.text
    assert _source_for(client, admin, qid, slo_code)["source"] == "inferred"

    # Decertifying again is refused; re-certifying works again.
    assert client.post(f"/api/questions/{qid}/slos/{slo_code}/decertify", headers=admin).status_code == 409
    assert client.post(f"/api/questions/{qid}/slos/{slo_code}/certify", headers=admin).status_code == 200
    assert _source_for(client, admin, qid, slo_code)["source"] == "school_certified"


def test_only_inferred_tags_are_certifiable_and_teachers_cannot_certify(client):
    admin = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    teacher = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    qid, _qcode, slo_code = _inferred_tag(chapter_no=6)

    # a teacher may not certify, even an inferred tag
    r = client.post(f"/api/questions/{qid}/slos/{slo_code}/certify", headers=teacher)
    assert r.status_code == 403, r.text
    assert _source_for(client, admin, qid, slo_code)["source"] == "inferred"

    # an authored tag is already vouched for: refused
    authored_qid, _c, authored_code = _inferred_tag(chapter_no=8, source="authored")
    r = client.post(f"/api/questions/{authored_qid}/slos/{authored_code}/certify", headers=admin)
    assert r.status_code == 409, r.text
    assert "authored" in r.json()["detail"]


def test_certified_tags_count_as_non_inferred_in_disclosure(client):
    # 1. the school's certified tags are an authoritative level for the matcher, in both modes
    assert "school_certified" in MatchPolicy(mode="strict").sources
    assert "school_certified" in MatchPolicy(mode="inclusive").sources

    # 2. a load_tags call for a school that certified reads school_certified, and for any other
    #    school reads inferred
    admin = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    qid, _qcode, slo_code = _inferred_tag(chapter_no=7)
    assert client.post(f"/api/questions/{qid}/slos/{slo_code}/certify", headers=admin).status_code == 200
    db, gen = _db()
    try:
        school_a = db.execute(select(SLOCertification.school_id).where(
            SLOCertification.question_id == qid)).scalar_one()
        mine = load_tags(db, [qid], school_id=school_a)[qid]
        theirs = load_tags(db, [qid], school_id=school_a + 999)[qid]
        assert [t[2] for t in mine] == ["school_certified"]
        assert [t[2] for t in theirs] == ["inferred"]
    finally:
        gen.close()

    # 3. the About-This-Paper disclosure: a certified tag is not counted as inferred, and the
    #    count appears alongside board and authored.
    section = {
        "code": "A", "matched": 3, "fell_back": 0, "skipped": False, "line": "ok",
        "sources": {"board": 1, "authored": 0, "school_certified": 2, "inferred": 0},
    }
    report = build_report([section], MatchPolicy(mode="inclusive"))
    assert report["inferred"] == 0 and report["certified"] == 2
    d = disclosure(report)
    assert d["lead"] is None, "a certified tag must not trigger the all-inferred caveat"
    assert d["all_inferred"] is False
    assert not any("inferred" in line and "certified" not in line for line in d["lines"])
    assert any("2 certified by this school's administrator" in line and "0 inferred" in line
               for line in d["lines"]), d["lines"]

    # 4. a paper whose tags are all inferred still gets the caveat (no regression)
    all_inferred = {
        "code": "A", "matched": 2, "fell_back": 0, "skipped": False, "line": "ok",
        "sources": {"board": 0, "authored": 0, "school_certified": 0, "inferred": 2},
    }
    assert disclosure(build_report([all_inferred], MatchPolicy(mode="inclusive")))["lead"]


def test_reports_stored_before_slice8_still_read(client):
    """A report with no school_certified key (written before Slice 8) must not crash."""
    old = {"applied": True, "classified": 2, "inferred": 2, "sections": [
        {"code": "A", "matched": 2, "sources": {"board": 0, "authored": 0, "inferred": 2}}]}
    d = disclosure(old)
    assert d["all_inferred"] is True
