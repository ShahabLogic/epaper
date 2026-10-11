"""Phase D — analytics, asserted against real data.

The analytics page is only useful if its numbers are right. Each test builds its own fresh school
(and its own teacher and questions), so the answers are exact. The shared board bank is visible to
every school, so checks on it use deltas against a baseline taken in the same test.

Covers the brief's list: top used, never used, duplicated, coverage heat-map, papers by teacher,
tenant isolation, and empty-bank shapes.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD, TEACHER_EMAIL, TEACHER_PASSWORD
from app.create_user import create_user
from app.database import SessionLocal
from app.main import app
from app.models import Question
from app.routers.questions import CHAPTER_TITLES


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def demo_admin(client):
    return _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def demo_teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


def _fresh_school(client, tag: str):
    """A new school with its own admin and teacher. Returns (name, admin_headers, teacher_headers)."""
    token = uuid.uuid4().hex[:8]
    name = f"Analytics {tag} {token}"
    r = client.post("/api/super/schools", headers=_super_headers(client),
                    json={"name": name, "slug": f"an-{tag}-{token}"})
    assert r.status_code == 201, r.text
    admin_email = f"admin-{token}@{tag}.pk"
    teacher_email = f"teacher-{token}@{tag}.pk"
    db = SessionLocal()
    try:
        create_user(db, email=admin_email, full_name="Admin", role="school_admin",
                    school=name, password="analytics-pass-1")
        create_user(db, email=teacher_email, full_name="Teacher", role="teacher",
                    school=name, password="analytics-pass-1")
        db.commit()
    finally:
        db.close()
    return (name, _login(client, admin_email, "analytics-pass-1"),
            _login(client, teacher_email, "analytics-pass-1"), teacher_email)


_SUPER = {}


def _super_headers(client):
    if not _SUPER:
        from app.config import SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD
        _SUPER.update(_login(client, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD))
    return _SUPER


def _question(client, headers, *, chapter=3, bloom=2, stem=None, item_type="short"):
    stem = stem or f"Explain the principle number {uuid.uuid4().hex[:10]} in plain words."
    r = client.post("/api/questions", headers=headers, json={
        "class_level": 9, "subject": "Physics", "chapter_no": chapter, "item_type": item_type,
        "bloom_level": bloom, "marks": 2, "stem_en": stem, "answer_en": "A short answer.",
    })
    assert r.status_code == 201, r.text
    return r.json()


def _analytics(client, headers):
    r = client.get("/api/admin/analytics", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _set_usage(question_id, count):
    db = SessionLocal()
    try:
        q = db.get(Question, question_id)
        q.usage_count = count
        if count:
            from datetime import datetime, timezone
            q.last_used_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


# --------------------------------------------------------------------------- access
def test_analytics_is_for_school_admins_only(client, demo_teacher):
    assert client.get("/api/admin/analytics", headers=demo_teacher).status_code == 403
    assert client.get("/api/admin/analytics").status_code in (401, 403)


# --------------------------------------------------------------------------- empty bank
def test_empty_school_has_the_right_shapes(client):
    name, admin, _, _ = _fresh_school(client, "empty")
    data = _analytics(client, admin)

    assert data["school"] == name
    assert data["bank"]["own"] == 0 and data["bank"]["archived_own"] == 0
    assert data["bank"]["visible"] == data["bank"]["shared"] + data["bank"]["own"]

    chapters = sorted(CHAPTER_TITLES)
    heat = data["heatmap"]
    assert [c["chapter_no"] for c in heat["chapters"]] == chapters
    assert len(heat["bloom_levels"]) == 6
    assert len(heat["cells"]) == len(chapters)
    assert all(len(row) == 6 for row in heat["cells"])
    assert all(isinstance(v, int) and v >= 0 for row in heat["cells"] for v in row)
    assert heat["max"] == max(max(row) for row in heat["cells"])

    usage = data["usage"]
    assert usage["papers"] == 0
    assert usage["questions_used"] + usage["never_used"] == data["bank"]["visible"]
    assert all(t["shared"] for t in usage["top"]) or usage["top"] == []

    # The school's own staff, and nobody else: the admin and the teacher created for it.
    staff = {t["role"]: t for t in data["teachers"]}
    assert set(staff) == {"school_admin", "teacher"}
    assert all(t["papers_created"] == 0 and t["last_paper_at"] is None for t in staff.values())


# --------------------------------------------------------------------------- never used
def test_never_used_counts_questions_the_school_has_not_used(client):
    _, admin, _, _ = _fresh_school(client, "never")
    before = _analytics(client, admin)
    _question(client, admin)
    _question(client, admin)
    after = _analytics(client, admin)

    assert after["bank"]["own"] == before["bank"]["own"] + 2
    assert after["usage"]["never_used"] == before["usage"]["never_used"] + 2
    assert after["usage"]["questions_used"] == before["usage"]["questions_used"]


# --------------------------------------------------------------------------- top used
def test_top_used_lists_the_most_used_first(client):
    _, admin, _, _ = _fresh_school(client, "top")
    first = _question(client, admin)
    second = _question(client, admin)
    unused = _question(client, admin)
    # Far above anything in the shared bank, so the order is exact and not a coincidence.
    _set_usage(first["id"], 1_000_000)
    _set_usage(second["id"], 500_000)

    usage = _analytics(client, admin)["usage"]
    top = usage["top"]
    assert top[0]["code"] == first["code"] and top[0]["usage_count"] == 1_000_000
    assert top[1]["code"] == second["code"]
    counts = [t["usage_count"] for t in top]
    assert counts == sorted(counts, reverse=True), "top list must be most-used first"
    assert all(t["usage_count"] > 0 for t in top), "a never-used question is not 'top used'"
    assert unused["code"] not in [t["code"] for t in top]
    assert top[0]["shared"] is False and top[0]["last_used_at"] is not None


def test_using_a_question_moves_it_from_never_used_to_used(client):
    _, admin, _, _ = _fresh_school(client, "moves")
    q = _question(client, admin)
    before = _analytics(client, admin)["usage"]
    _set_usage(q["id"], 3)
    after = _analytics(client, admin)["usage"]
    assert after["never_used"] == before["never_used"] - 1
    assert after["questions_used"] == before["questions_used"] + 1


# --------------------------------------------------------------------------- heat-map
def test_heatmap_cell_counts_match_the_school_bank(client):
    _, admin, _, _ = _fresh_school(client, "heat")
    base = _analytics(client, admin)["heatmap"]
    rows = {c["chapter_no"]: i for i, c in enumerate(base["chapters"])}
    cols = {b["level"]: j for j, b in enumerate(base["bloom_levels"])}

    _question(client, admin, chapter=3, bloom=2)
    _question(client, admin, chapter=3, bloom=2)
    _question(client, admin, chapter=5, bloom=6)
    after = _analytics(client, admin)["heatmap"]

    def cell(h, chapter, bloom):
        return h["cells"][rows[chapter]][cols[bloom]]

    assert cell(after, 3, 2) == cell(base, 3, 2) + 2
    assert cell(after, 5, 6) == cell(base, 5, 6) + 1
    assert cell(after, 3, 1) == cell(base, 3, 1), "untouched cells must not move"
    assert after["max"] >= cell(after, 3, 2)


# --------------------------------------------------------------------------- duplicated
def test_a_near_duplicate_pair_is_queued_then_leaves_once_decided(client):
    _, admin, _, _ = _fresh_school(client, "dup")
    wording = ("Define the term velocity in one sentence and give a unit "
               "for it in the metric system")
    a = _question(client, admin, stem=wording)
    b = _question(client, admin, stem=wording)
    low, high = sorted([a["id"], b["id"]])

    queue = client.get("/api/admin/duplicates", headers=admin).json()
    pair = [p for p in queue["open"] if p["low"]["id"] == low and p["high"]["id"] == high]
    assert pair, "identical stems must be queued as a near-duplicate"
    assert pair[0]["similarity"] >= queue["threshold"]
    assert pair[0]["low"]["editable"] and pair[0]["high"]["editable"]
    decided_before = queue["decided_total"]

    r = client.post("/api/admin/duplicates/decide", headers=admin, json={
        "low_id": low, "high_id": high, "decision": "keep_both", "note": "distinct items"})
    assert r.status_code == 201, r.text

    after = client.get("/api/admin/duplicates", headers=admin).json()
    assert not [p for p in after["open"] if p["low"]["id"] == low and p["high"]["id"] == high]
    assert after["decided_total"] == decided_before + 1
    recorded = [d for d in after["decided"] if d["low"]["id"] == low and d["high"]["id"] == high]
    assert recorded and recorded[0]["decision"]["decision"] == "keep_both"


def test_a_school_cannot_decide_on_another_schools_question(client):
    """Two fresh schools only. Writing into the seeded Demo school here would change counts that
    other tests rely on (test_slice1 expects exactly 137 visible questions)."""
    _, mine_admin, _, _ = _fresh_school(client, "xdec")
    _, theirs_admin, _, _ = _fresh_school(client, "xdec2")
    mine = _question(client, mine_admin)
    theirs = _question(client, theirs_admin)     # owned by a different school
    low, high = sorted([mine["id"], theirs["id"]])
    r = client.post("/api/admin/duplicates/decide", headers=mine_admin, json={
        "low_id": low, "high_id": high, "decision": "keep_both"})
    assert r.status_code == 404, r.text


# --------------------------------------------------------------------------- papers by teacher
def test_papers_are_counted_for_the_teacher_who_made_them(client):
    _, admin, teacher, teacher_email = _fresh_school(client, "papers")
    before = _analytics(client, admin)
    row_before = next(t for t in before["teachers"] if t["email"] == teacher_email)

    patterns = client.get("/api/patterns", headers=teacher).json()
    assert patterns, "the teacher must see the board patterns"
    r = client.post("/api/papers/generate", headers=teacher,
                    json={"pattern_code": patterns[0]["code"], "seed": 11})
    assert r.status_code in (200, 201), r.text

    after = _analytics(client, admin)
    row = next(t for t in after["teachers"] if t["email"] == teacher_email)
    assert row["papers_created"] == row_before["papers_created"] + 1
    assert row["last_paper_at"] is not None
    assert after["usage"]["papers"] == before["usage"]["papers"] + 1


# --------------------------------------------------------------------------- tenant isolation
def test_one_schools_analytics_never_show_another_schools_people_or_papers(client, demo_admin):
    _, other_admin, _, other_teacher_email = _fresh_school(client, "iso")
    own = _question(client, other_admin, stem="Isolation marker " + uuid.uuid4().hex)

    other = _analytics(client, other_admin)
    demo = _analytics(client, demo_admin)

    other_emails = {t["email"] for t in other["teachers"]}
    demo_emails = {t["email"] for t in demo["teachers"]}
    assert other_teacher_email in other_emails
    assert not (other_emails & demo_emails), "teacher lists must not overlap across schools"
    assert SCHOOL_ADMIN_EMAIL in demo_emails and SCHOOL_ADMIN_EMAIL not in other_emails

    assert own["code"] not in [t["code"] for t in demo["usage"]["top"]]
    demo_queue = client.get("/api/admin/duplicates", headers=demo_admin).json()
    assert own["id"] not in [p["low"]["id"] for p in demo_queue["open"]] + \
        [p["high"]["id"] for p in demo_queue["open"]]
    assert other["school"] != demo["school"]
