"""Tier B — the confirmed spec, expressed as tests.

Spec (2026-10-07, user-confirmed):

* quarantined by default; no teacher/admin/student can see it until enabled
* per-school, SchoolAdmin-only (no teacher-level toggle, no cross-school sharing)
* enabling requires accepting a VERSIONED liability disclaimer, logged with
  user_id, school_id, timestamp, IP, user_agent, disclaimer_version
* a new disclaimer version forces re-acceptance before Tier B stays enabled
* teachers see Tier B; students never do
* every use is marked (`tier_b_usage`) and every paper discloses the pool state
* disabling is immediate; papers already generated stay viewable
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

from app import config  # noqa: E402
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
from app.models import Question, School, TierBConsent, TierBUsage  # noqa: E402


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
def admin(client):
    return _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def student(client):
    return _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)


def _tier_b_ids(client, headers):
    rows = client.get("/api/questions?item_type=mcq&limit=1000", headers=headers).json()
    return {r["code"] for r in rows if r["tier"] == "B"}


# --------------------------------------------------------------------------- defaults
def test_tier_b_off_by_default_and_invisible(client, db, teacher, student):
    demo = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    assert demo.enable_tier_b_pool is False
    assert demo.tier_b_active is False
    assert _tier_b_ids(client, teacher) == set(), "quarantined rows must not be visible"
    assert _tier_b_ids(client, student) == set()


def test_bare_enable_is_refused(client, admin):
    """No silent path: an enable without the acknowledgement payload is rejected."""
    r = client.post(
        "/api/admin/tier-b/enable", headers=admin,
        json={"disclaimer_version": config.TIER_B_DISCLAIMER_VERSION, "acknowledged": False},
    )
    assert r.status_code == 400
    assert "acknowledg" in r.text.lower()
    assert client.get("/api/admin/tier-b", headers=admin).json()["enabled"] is False


def test_wrong_disclaimer_version_is_refused(client, admin):
    r = client.post(
        "/api/admin/tier-b/enable", headers=admin,
        json={"disclaimer_version": "0.0-stale", "acknowledged": True},
    )
    assert r.status_code == 409
    assert client.get("/api/admin/tier-b", headers=admin).json()["enabled"] is False


def test_teacher_cannot_toggle_tier_b(client, teacher):
    """SchoolAdmin-only: a teacher gets 403, never a toggle."""
    assert client.post(
        "/api/admin/tier-b/enable", headers=teacher,
        json={"disclaimer_version": config.TIER_B_DISCLAIMER_VERSION, "acknowledged": True},
    ).status_code == 403
    assert client.post("/api/admin/tier-b/disable", headers=teacher).status_code == 403


# --------------------------------------------------------------------------- enabling
def test_enable_requires_acknowledgement_and_records_consent(client, db, admin):
    r = client.post(
        "/api/admin/tier-b/enable", headers=admin,
        json={"disclaimer_version": config.TIER_B_DISCLAIMER_VERSION, "acknowledged": True},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enabled"] is True and body["active"] is True
    assert body["accepted_version"] == config.TIER_B_DISCLAIMER_VERSION
    assert body["needs_reacceptance"] is False

    db.expire_all()
    consent = db.execute(select(TierBConsent)).scalars().first()
    assert consent is not None, "acceptance must be recorded as evidence"
    assert consent.disclaimer_version == config.TIER_B_DISCLAIMER_VERSION
    assert consent.ip_address, "IP address must be logged"
    assert consent.user_agent, "user agent must be logged"
    assert consent.accepted_at is not None
    assert consent.user_id is not None


def test_tier_b_visible_to_teachers_only(client, teacher, student):
    """Spec: 'Tier B questions become visible to that school's teachers only.'"""
    assert len(_tier_b_ids(client, teacher)) > 0, "an enabled school's teachers see the pool"
    assert _tier_b_ids(client, student) == set(), "a Student must never see Tier B"


def test_tier_b_never_crosses_schools(client, db, teacher):
    other = db.execute(
        select(School).where(School.name == "Second School")
    ).scalars().first()
    assert other.tier_b_active is False
    other_teacher = _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)
    assert _tier_b_ids(client, other_teacher) == set(), \
        "another school's teacher must not see this school's enabled pool"


def test_generation_marks_every_tier_b_use(client, db, admin, teacher):
    """Force a Tier B draw by pushing every non-Tier-B MCQ out of Class 9, then restore."""
    # self-sufficient: works whether or not the enable test ran first in this session
    client.post("/api/admin/tier-b/enable", headers=admin,
                json={"disclaimer_version": config.TIER_B_DISCLAIMER_VERSION,
                      "acknowledged": True})
    demo = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    # every Class 9 MCQ that is NOT Tier B, whatever slice added it: Tier A, an import,
    # or a question a later test authored. Only the Tier B pool is left in scope.
    a_rows = db.execute(
        select(Question).where(
            Question.class_level == 9, Question.item_type == "mcq", Question.tier != "B"
        )
    ).scalars().all()
    for q in a_rows:
        q.class_level = 8          # out of scope for a Class 9 paper, so only Tier B remains
    db.commit()

    try:
        r = client.post("/api/papers/generate", headers=teacher,
                        json={"pattern_code": "PB-BISE-C9-PHY", "seed": 4242})
        assert r.status_code == 201, r.text
        paper = r.json()
        assert paper["contains_tier_b"] is True, "the paper must record that it used Tier B"
        assert paper["tier_b_enabled"] is True

        db.expire_all()
        uses = db.execute(
            select(TierBUsage).where(TierBUsage.paper_id == paper["id"])
        ).scalars().all()
        assert len(uses) >= 12, "every Tier B question used must be logged individually"
        assert all(u.school_id == demo.id for u in uses)
        assert all(u.user_id is not None for u in uses)
    finally:
        for q in a_rows:
            q.class_level = 9
        db.commit()


def test_disable_is_immediate_but_old_papers_stay_viewable(client, db, admin, teacher):
    before = client.get("/api/papers", headers=teacher).json()
    assert before, "the teacher has papers from the previous test"

    r = client.post("/api/admin/tier-b/disable", headers=admin)
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert _tier_b_ids(client, teacher) == set(), "disabling takes effect at once"

    paper_id = before[0]["id"]
    again = client.get(f"/api/papers/{paper_id}", headers=teacher)
    assert again.status_code == 200, "work already generated must not be lost"


def test_version_bump_forces_reacceptance(client, db, admin):
    """A school that accepted an older disclaimer must re-accept before Tier B stays on.

    The "new version" is simulated at the data layer (the school's stored version is
    an older string) rather than by monkeypatching `app.config`: `test_migrations.py`
    re-imports the app package, so a module reference held from collection time is not
    guaranteed to be the one the live router reads.
    """
    current = client.get("/api/admin/tier-b", headers=admin).json()["required_version"]

    # enabled under the wording this school had accepted
    client.post("/api/admin/tier-b/enable", headers=admin,
                json={"disclaimer_version": current, "acknowledged": True})

    # the disclaimer text changes -> the stored version is now stale
    school = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    school.tier_b_disclaimer_version = "0.9-old"
    db.commit()

    state = client.get("/api/admin/tier-b", headers=admin).json()
    assert state["active"] is False, "Tier B must fail CLOSED when the version is stale"
    assert state["needs_reacceptance"] is True
    assert state["required_version"] == current
    assert _tier_b_ids(client, _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)) == set()

    # the admin re-accepts the current wording
    ok = client.post("/api/admin/tier-b/enable", headers=admin,
                     json={"disclaimer_version": current, "acknowledged": True})
    assert ok.status_code == 200 and ok.json()["active"] is True

    db.expire_all()
    versions = {c.disclaimer_version for c in db.execute(select(TierBConsent)).scalars().all()}
    assert "0.9-old" not in versions
    assert current in versions, "the re-acceptance is kept as evidence"


def test_sources_registry_lists_licences_and_state(client, admin):
    r = client.get("/api/admin/sources", headers=admin)
    assert r.status_code == 200
    body = r.json()
    names = {s["name"] for s in body["sources"]}
    assert "MBZUAI/UrduMMLU" in names and "Ustad 360" in names
    urdummlu = next(s for s in body["sources"] if s["name"] == "MBZUAI/UrduMMLU")
    assert urdummlu["license"] == "CC-BY-4.0" and urdummlu["license_url"]
    assert urdummlu["question_count"] > 0
    assert urdummlu["last_disclaimer_accepted_at"], "the acceptance date is part of the record"
    assert "statement_of_limitation" in urdummlu


def test_audit_trail_records_enable_and_disable(client, admin):
    rows = client.get("/api/admin/audit?limit=200", headers=admin).json()
    actions = [r["action"] for r in rows]
    assert "tier_b.enabled" in actions and "tier_b.disabled" in actions
    enabled = next(r for r in rows if r["action"] == "tier_b.enabled")
    assert enabled["actor"], "the audit row names who flipped it"
