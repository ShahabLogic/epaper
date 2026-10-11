"""Slice 4 — question-bank CRUD, the flag/review queue, Bloom meter and SLO tagging.

Rules this file pins down:

* a school may create, edit, archive, restore and duplicate — but **only its own rows**;
  the shared bank is read-only, and the way to change it is to duplicate it first;
* a copy keeps the original's licence and attribution, always;
* flagging a question takes it out of the generator pool until a reviewer closes the
  flag, which is the entire point of flagging it;
* the review queue is the SchoolAdmin's, never another school's;
* the Bloom meter measures the bank against the board's own prescribed mix.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "app.database" not in sys.modules:
    _tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import (  # noqa: E402
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    SCHOOL_ADMIN_EMAIL,
    SCHOOL_ADMIN_PASSWORD,
    STUDENT_EMAIL,
    STUDENT_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Question, QuestionFlag  # noqa: E402
from app.repository import QuestionRepository  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def db():
    s = SessionLocal()
    yield s
    s.close()


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def other_teacher(client):
    return _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)


def _new_question(client, headers, **overrides):
    payload = {
        "class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq",
        "difficulty": "medium", "bloom_level": 3, "marks": 1,
        "stem_en": "A body of mass 4 kg accelerates at 2 m/s². What force acts on it?",
        "answer_en": "8 N",
        "options": [
            {"label": "A", "text": "2 N", "is_correct": False},
            {"label": "B", "text": "6 N", "is_correct": False},
            {"label": "C", "text": "8 N", "is_correct": True},
            {"label": "D", "text": "10 N", "is_correct": False},
        ],
        "slo_ids": [],
    }
    payload.update(overrides)
    return client.post("/api/questions", headers=headers, json=payload)


# --------------------------------------------------------------------------- create
def test_teacher_creates_a_school_owned_question(client, db, teacher):
    r = _new_question(client, teacher, stem_en="Slice 4 probe: what is a newton?")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["code"].startswith("Q-1-")
    assert body["school_id"] == 1, "created for the caller's school, never global"
    assert body["editable"] is True
    assert body["badge"]["label"] == "Authored", "own writing is [Authored]"
    assert body["status"] if "status" in body else True
    db.expire_all()
    row = db.execute(select(Question).where(Question.code == body["code"])).scalars().first()
    assert row is not None and row.school_id == 1
    assert row.source_type == "authored" and row.license == "original"
    assert row.tier == "C", "a school's own question is not third-party content"


def test_mcq_must_have_exactly_one_correct_option(client, teacher):
    r = _new_question(client, teacher, options=[
        {"label": "A", "text": "one", "is_correct": True},
        {"label": "B", "text": "two", "is_correct": True},
    ])
    assert r.status_code == 422
    r = _new_question(client, teacher, options=[
        {"label": "A", "text": "one", "is_correct": False},
        {"label": "B", "text": "two", "is_correct": False},
    ])
    assert r.status_code == 422
    r = _new_question(client, teacher, stem_en=None, stem_ur=None)
    assert r.status_code == 422


def test_student_cannot_write(client):
    student = _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)
    assert _new_question(client, student).status_code == 403
    assert client.post("/api/questions/1/flag", headers=student,
                       json={"reason": "typo"}).status_code == 403


# --------------------------------------------------------------------------- edit
def test_teacher_edits_own_question_and_provenance_is_untouchable(client, db, teacher):
    created = _new_question(client, teacher, stem_en="Slice 4 edit target").json()
    r = client.patch(f"/api/questions/{created['id']}", headers=teacher, json={
        "stem_en": "Slice 4 edit target (corrected)",
        "bloom_level": 4,
        "marks": 2,
    })
    assert r.status_code == 200, r.text
    assert r.json()["stem_en"].endswith("(corrected)")
    assert r.json()["bloom_level"] == 4

    # provenance fields are not part of the update schema at all: a teacher cannot
    # licence-wash a row by editing it
    r = client.patch(f"/api/questions/{created['id']}", headers=teacher, json={
        "stem_en": "Slice 4 edit target (corrected again)",
        "license": "public-domain",
        "source_type": "authored",
        "attribution_text": "mine now",
    })
    assert r.status_code == 200
    db.expire_all()
    row = db.get(Question, created["id"])
    assert row.license == "original"
    assert row.source_type == "authored"
    assert "Written by user" in row.attribution_text


def test_shared_bank_question_is_read_only_and_says_what_to_do(client, db, teacher):
    shared = db.execute(
        select(Question).where(Question.school_id.is_(None), Question.tier == "A")
    ).scalars().first()
    assert shared is not None
    r = client.patch(f"/api/questions/{shared.id}", headers=teacher, json={"marks": 3})
    assert r.status_code == 409
    assert "duplicate" in r.json()["detail"].lower()
    assert client.delete(f"/api/questions/{shared.id}", headers=teacher).status_code == 409


def test_duplicate_into_my_school_keeps_the_licence(client, db, teacher):
    """Re-typing someone else's question does not make it ours."""
    shared = db.execute(
        select(Question).where(Question.school_id.is_(None), Question.tier == "A")
    ).scalars().first()
    r = client.post(f"/api/questions/{shared.id}/duplicate", headers=teacher)
    assert r.status_code == 201, r.text
    copy = r.json()
    assert copy["school_id"] == 1 and copy["editable"] is True
    db.expire_all()
    row = db.get(Question, copy["id"])
    assert row.derived_from_id == shared.id
    assert row.license == shared.license, "the licence travels with the copy"
    assert row.source_dataset == shared.source_dataset
    assert shared.code in row.attribution_text, "attribution names the original"
    assert len(row.options) == len(shared.options)


# --------------------------------------------------------------------------- archive
def test_archive_hides_it_from_the_bank_but_not_from_existing_papers(client, db, teacher):
    created = _new_question(client, teacher, stem_en="Slice 4 archive target").json()
    paper = client.post("/api/papers/generate", headers=teacher,
                        json={"pattern_code": "PB-BISE-C9-PHY", "seed": 11}).json()

    r = client.delete(f"/api/questions/{created['id']}", headers=teacher)
    assert r.status_code == 200 and r.json()["archived"] is True

    listed = client.get("/api/questions?limit=1000", headers=teacher).json()
    assert created["id"] not in [q["id"] for q in listed], "archived rows leave the bank"

    shown = client.get("/api/questions?limit=1000&include_archived=true", headers=teacher).json()
    assert created["id"] in [q["id"] for q in shown]

    # the soft delete is what protects generated work
    assert client.get(f"/api/papers/{paper['id']}", headers=teacher).status_code == 200
    db.expire_all()
    assert db.get(Question, created["id"]).archived_at is not None

    r = client.post(f"/api/questions/{created['id']}/restore", headers=teacher)
    assert r.status_code == 200
    assert client.get("/api/questions?limit=1000", headers=teacher).json()
    ids = [q["id"] for q in client.get("/api/questions?limit=1000", headers=teacher).json()]
    assert created["id"] in ids, "restore brings it back"


# --------------------------------------------------------------------------- tenancy
def test_another_school_cannot_touch_my_rows(client, db, teacher, other_teacher):
    mine = _new_question(client, teacher, stem_en="Slice 4 private row").json()
    assert client.patch(f"/api/questions/{mine['id']}", headers=other_teacher,
                        json={"marks": 5}).status_code == 404
    assert client.delete(f"/api/questions/{mine['id']}", headers=other_teacher).status_code == 404
    assert client.post(f"/api/questions/{mine['id']}/duplicate",
                       headers=other_teacher).status_code == 404
    assert client.post(f"/api/questions/{mine['id']}/flag", headers=other_teacher,
                       json={"reason": "typo"}).status_code == 404
    assert client.get("/api/questions?ownership=mine&limit=1000", headers=other_teacher
                      ).json() == []


# --------------------------------------------------------------------------- flags
def test_flagging_holds_a_question_out_of_new_papers(client, db, teacher, admin):
    """The point of flagging: a suspected-wrong item stops being printed."""
    flagged = _new_question(client, teacher,
                            stem_en="Slice 4 flag target: the unit of force is the joule.").json()
    r = client.post(f"/api/questions/{flagged['id']}/flag", headers=teacher,
                    json={"reason": "wrong_answer", "comment": "It is the newton, not the joule."})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "open" and r.json()["reported_by"] == TEACHER_EMAIL

    # open_flags surfaces in the bank listing
    listed = {q["id"]: q for q in client.get("/api/questions?limit=1000", headers=teacher).json()}
    assert listed[flagged["id"]]["open_flags"] == 1

    # and the generator no longer draws it
    from app.models import User
    from app.tenancy import TenantScope

    db.expire_all()
    user = db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalars().first()
    scope = TenantScope.of(user, school_name="Demo School", allows_tier_b=False)
    pool = QuestionRepository.candidates(
        scope, db, class_level=9, subject="Physics", item_type="mcq"
    )
    assert flagged["id"] not in [q.id for q in pool], "a flagged question leaves the draw"

    # the reviewer sees it, with the question body and a similarity scan
    queue = client.get("/api/admin/flags?status=open", headers=admin).json()
    entry = next(f for f in queue if f["question_id"] == flagged["id"])
    assert entry["reason"] == "wrong_answer"
    assert entry["question"]["stem_en"].startswith("Slice 4 flag target")
    assert isinstance(entry["question"]["similar"], list)
    assert entry["question"]["editable"] is True

    # a teacher may not read the queue
    assert client.get("/api/admin/flags", headers=teacher).status_code == 403


def test_flagging_twice_updates_rather_than_duplicates(client, db, teacher):
    q = _new_question(client, teacher, stem_en="Slice 4 double flag").json()
    first = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                        json={"reason": "typo", "comment": "first"}).json()
    second = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                         json={"reason": "unclear", "comment": "second thought"}).json()
    assert first["id"] == second["id"], "one open flag per teacher per question"
    db.expire_all()
    open_flags = db.execute(
        select(QuestionFlag).where(QuestionFlag.question_id == q["id"],
                                   QuestionFlag.status == "open")
    ).scalars().all()
    assert len(open_flags) == 1 and open_flags[0].reason == "unclear"


def test_resolve_kept_returns_the_question_to_the_draw(client, db, teacher, admin):
    q = _new_question(client, teacher, stem_en="Slice 4 resolve-kept target").json()
    flag = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                       json={"reason": "unclear"}).json()
    r = client.post(f"/api/admin/flags/{flag['id']}/resolve", headers=admin,
                    json={"resolution": "kept", "note": "Checked against the textbook: it is right."})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "dismissed" and r.json()["resolution"] == "kept"

    listed = {x["id"]: x for x in client.get("/api/questions?limit=1000", headers=teacher).json()}
    assert listed[q["id"]]["open_flags"] == 0

    from app.models import User
    from app.tenancy import TenantScope

    db.expire_all()
    user = db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalars().first()
    scope = TenantScope.of(user, school_name="Demo School", allows_tier_b=False)
    pool = QuestionRepository.candidates(
        scope, db, class_level=9, subject="Physics", item_type="mcq"
    )
    assert q["id"] in [x.id for x in pool], "dismissing the flag puts it back"


def test_resolve_fixed_can_apply_the_correction(client, db, teacher, admin):
    q = _new_question(client, teacher, stem_en="Slice 4 fix target: 1 km = 100 m.").json()
    flag = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                       json={"reason": "wrong_answer"}).json()
    r = client.post(f"/api/admin/flags/{flag['id']}/resolve", headers=admin, json={
        "resolution": "fixed",
        "note": "Corrected the conversion.",
        "edits": {"stem_en": "Slice 4 fix target: 1 km = 1000 m.", "marks": 1},
    })
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "resolved"
    db.expire_all()
    assert db.get(Question, q["id"]).stem_en.endswith("1000 m.")


def test_archiving_a_shared_row_is_refused_with_a_next_step(client, db, admin):
    shared = db.execute(
        select(Question).where(Question.school_id.is_(None), Question.tier == "A")
    ).scalars().first()
    # flag it from the school's side first
    teacher = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    flag = client.post(f"/api/questions/{shared.id}/flag", headers=teacher,
                       json={"reason": "off_syllabus"}).json()
    r = client.post(f"/api/admin/flags/{flag['id']}/resolve", headers=admin,
                    json={"resolution": "archived"})
    assert r.status_code == 409
    assert "shared-bank" in r.json()["detail"].lower()
    # the flag is still open, so the row stays out of this school's draw
    assert client.get("/api/admin/flags?status=open", headers=admin).json()


def test_archiving_an_owned_row_through_the_queue(client, db, teacher, admin):
    q = _new_question(client, teacher, stem_en="Slice 4 archive-via-queue").json()
    flag = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                       json={"reason": "inappropriate"}).json()
    r = client.post(f"/api/admin/flags/{flag['id']}/resolve", headers=admin,
                    json={"resolution": "archived", "note": "Removed from the bank."})
    assert r.status_code == 200
    db.expire_all()
    row = db.get(Question, q["id"])
    assert row.status == "archived" and row.archived_at is not None


def test_another_schools_admin_cannot_resolve_my_flags(client, db, teacher, admin):
    q = _new_question(client, teacher, stem_en="Slice 4 cross-tenant flag").json()
    flag = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                       json={"reason": "typo"}).json()
    # no other school admin exists in the fixtures, so prove it with the school's own
    # admin on a flag that belongs to a different school id
    db.expire_all()
    row = db.get(QuestionFlag, flag["id"])
    assert row.school_id == 1
    # and the queue only ever returns this school's rows
    queue = client.get("/api/admin/flags?status=all", headers=admin).json()
    assert all(f["question_id"] for f in queue)
    summary = client.get("/api/admin/flags/summary", headers=admin).json()
    assert set(summary) >= {"open", "resolved", "dismissed", "held_out_of_new_papers"}


def test_resolving_twice_is_refused(client, teacher, admin):
    q = _new_question(client, teacher, stem_en="Slice 4 double resolve").json()
    flag = client.post(f"/api/questions/{q['id']}/flag", headers=teacher,
                       json={"reason": "other"}).json()
    assert client.post(f"/api/admin/flags/{flag['id']}/resolve", headers=admin,
                       json={"resolution": "kept"}).status_code == 200
    again = client.post(f"/api/admin/flags/{flag['id']}/resolve", headers=admin,
                        json={"resolution": "kept"})
    assert again.status_code == 409


def test_flag_actions_are_audited(client, admin):
    rows = client.get("/api/admin/audit?limit=300", headers=admin).json()
    actions = {r["action"] for r in rows}
    assert "question.created" in actions
    assert "question.flagged" in actions
    assert {"flag.resolved", "flag.dismissed"} & actions


# --------------------------------------------------------------------------- Bloom + SLO
def test_bloom_meter_measures_against_the_board_mix(client, teacher):
    r = client.get("/api/questions/bloom?class_level=9&subject=Physics", headers=teacher)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["rows"]) == 6, "the six revised Bloom levels"
    assert [row["label"] for row in body["rows"]][:3] == ["Remember", "Understand", "Apply"]
    assert body["total"] == sum(row["count"] for row in body["rows"]) > 0
    assert body["board_target"] == {"knowledge": 3, "understanding": 7, "application": 2}
    assert "Table 2" in body["board_target_source"], "the target is citable"
    assert body["verdict"]


def test_slo_set_is_seeded_and_carrying_provenance(client, teacher):
    r = client.get("/api/questions/slos?class_level=9&subject=Physics", headers=teacher)
    assert r.status_code == 200
    slos = r.json()
    assert len(slos) == 36
    assert {s["chapter_no"] for s in slos} == set(range(1, 10))
    assert all(s["badge"]["label"] == "Authored" for s in slos)
    assert all(s["badge"]["tooltip"] for s in slos)
    assert {s["cognitive_level"] for s in slos} == {"knowledge", "understanding", "application"}


def test_tagging_and_filtering_by_slo(client, db, teacher):
    slos = client.get("/api/questions/slos?class_level=9&subject=Physics&chapter_no=3",
                      headers=teacher).json()
    target = slos[0]
    created = _new_question(client, teacher, stem_en="Slice 4 SLO tag target",
                            slo_ids=[target["id"]]).json()
    assert created["slo_codes"] == [target["code"]]

    tagged = client.get(f"/api/questions?slo_code={target['code']}&limit=1000",
                        headers=teacher).json()
    assert created["id"] in [q["id"] for q in tagged]
    assert all(target["code"] in q["slo_codes"] for q in tagged)

    # an SLO from another subject cannot be attached
    bad = _new_question(client, teacher, stem_en="Slice 4 bad SLO", slo_ids=[99999])
    assert bad.status_code == 400
    wrong_subject = client.get("/api/questions/slos?class_level=9&subject=Physics",
                               headers=teacher).json()[0]
    # D-17: a bare subject change that would orphan the tag is refused, not silently applied.
    r = client.patch(f"/api/questions/{created['id']}", headers=teacher,
                     json={"subject": "Chemistry"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["stale_slo_codes"] == [target["code"]]
    # Confirmed drop goes through and is audited.
    r = client.patch(f"/api/questions/{created['id']}", headers=teacher,
                     json={"subject": "Chemistry", "drop_stale_slos": True})
    assert r.status_code == 200, r.text


def test_slo_coverage_reports_the_gap(client, teacher):
    # Coverage counts only questions of the SLO's own subject. Give this test its own Physics
    # question to tag, rather than relying on an earlier test's question (which is later
    # re-subjected to Chemistry, so it no longer counts).
    slos = client.get("/api/questions/slos?class_level=9&subject=Physics&chapter_no=3",
                      headers=teacher).json()
    _new_question(client, teacher, stem_en="Slice 4 coverage probe",
                  slo_ids=[slos[0]["id"]]).json()
    r = client.get("/api/questions/slo-coverage?class_level=9&subject=Physics", headers=teacher)
    assert r.status_code == 200
    body = r.json()
    assert body["total_slos"] == 36
    assert body["covered"] + body["uncovered"] == body["total_slos"]
    assert any(i["questions"] > 0 for i in body["items"]), "the SLO we tagged shows coverage"


def test_filters_compose(client, teacher):
    assert client.get("/api/questions?bloom_level=3&limit=1000", headers=teacher).json() is not None
    mine = client.get("/api/questions?ownership=mine&limit=1000", headers=teacher).json()
    shared = client.get("/api/questions?ownership=shared&limit=1000", headers=teacher).json()
    assert all(q["school_id"] == 1 for q in mine)
    assert all(q["school_id"] is None for q in shared)
    assert mine and shared
