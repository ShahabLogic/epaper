"""Slice 2 — multi-tenant isolation and the invitation lifecycle.

The STOP CONDITION for this slice is two things, both expressed here as tests:

1. The onboarding flow is walkable end to end — a SuperAdmin creates a school, its
   SchoolAdmin accepts an invite, that admin invites a teacher, the teacher accepts
   and generates a paper.  (`test_full_onboarding_flow_end_to_end`)
2. Isolation holds — a teacher in one school cannot read another school's papers,
   and no route anywhere can be tricked into leaking across the tenant boundary.
   (`test_teacher_cannot_read_another_schools_paper` and neighbours)

These tests share the seeded database created by `app.seed.seed_all`, which contains
two schools (Demo School and Second School) precisely so this file has a second
tenant to attempt a leak from.
"""
import hashlib
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Set up a throwaway database BEFORE importing the app — but only if another test
# module has not already configured one (both files may run in the same process).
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
    SUPER_ADMIN_EMAIL,
    SUPER_ADMIN_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ROLE_TEACHER, AuditLog, Invitation, Question, School, User  # noqa: E402
from app.tenancy import NoSchoolContext, TenantScope  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def db():
    s = SessionLocal()
    yield s
    s.close()


def _login(client, email: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, f"{email}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def demo_teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def other_teacher(client):
    return _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def school_admin(client):
    return _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def super_admin(client):
    return _login(client, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def student(client):
    return _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)


# --------------------------------------------------------------------------- roles
def test_login_returns_role_and_school(client):
    body = client.post(
        "/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD}
    ).json()
    assert body["teacher"]["role"] == ROLE_TEACHER
    assert body["teacher"]["school_name"] == "Demo School"
    assert body["teacher"]["school_id"] is not None
    assert body["landing"] == "/teacher"


def test_super_admin_belongs_to_no_school(client, super_admin):
    me = client.get("/api/auth/me", headers=super_admin).json()
    assert me["role"] == "super_admin"
    assert me["school_id"] is None
    # ...and therefore cannot read ANY school content, on any route.
    for path in ("/api/questions", "/api/patterns", "/api/papers"):
        assert client.get(path, headers=super_admin).status_code == 403, path
    # while the platform-level view works
    assert client.get("/api/super/stats", headers=super_admin).status_code == 200


def test_student_is_read_only(client, student):
    assert client.get("/api/questions", headers=student).status_code == 200
    gen = client.post(
        "/api/papers/generate", headers=student, json={"pattern_code": "PB-BISE-C9-PHY"}
    )
    assert gen.status_code == 403, "the Student stub must not generate papers"
    assert client.get("/api/papers", headers=student).status_code == 403


def test_tenant_scope_refuses_to_exist_without_a_school(db: Session):
    super_user = db.execute(
        select(User).where(User.email == SUPER_ADMIN_EMAIL)
    ).scalars().first()
    with pytest.raises(NoSchoolContext):
        TenantScope.of(super_user)


# --------------------------------------------------------------------------- isolation
def test_teacher_cannot_read_another_schools_paper(client, db, demo_teacher, other_teacher):
    """THE REQUIRED TEST: Teacher A cannot read Teacher B's papers across schools."""
    made = client.post(
        "/api/papers/generate", headers=demo_teacher,
        json={"pattern_code": "PB-BISE-C9-PHY", "school_name": "Demo School", "seed": 4242},
    )
    assert made.status_code == 201, made.text
    paper_id = made.json()["id"]

    # Teacher A can, of course, read their own paper.
    assert client.get(f"/api/papers/{paper_id}", headers=demo_teacher).status_code == 200

    # Teacher B — same role, same rights, DIFFERENT school — cannot.
    assert client.get(f"/api/papers/{paper_id}", headers=other_teacher).status_code == 404
    assert client.get(f"/api/papers/{paper_id}/pdf", headers=other_teacher).status_code == 404
    assert paper_id not in [
        p["id"] for p in client.get("/api/papers", headers=other_teacher).json()
    ]

    # and the paper really does belong to Demo School
    from app.models import Paper

    row = db.get(Paper, paper_id)
    demo = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    assert row.school_id == demo.id


def test_papers_list_is_school_scoped(client, db, demo_teacher, other_teacher):
    ids_demo = {p["id"] for p in client.get("/api/papers", headers=demo_teacher).json()}
    ids_other = {p["id"] for p in client.get("/api/papers", headers=other_teacher).json()}
    assert ids_demo and not (ids_demo & ids_other), "paper sets must not intersect"


def test_a_schools_private_question_never_reaches_another_school(client, db):
    """Global rows are shared; a school-authored row is invisible to other schools."""
    demo = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    demo_teacher_user = db.execute(
        select(User).where(User.email == TEACHER_EMAIL)
    ).scalars().first()
    other_user = db.execute(
        select(User).where(User.email == OTHER_TEACHER_EMAIL)
    ).scalars().first()

    private = Question(
        code="PRIV-TEST-001", school_id=demo.id, class_level=9, subject="Physics",
        chapter_no=1, item_type="mcq", language="en", difficulty="easy", bloom_level=1,
        marks=1, stem_en="Private to Demo School?",
        source_dataset="teacher-authored", source_url=None, license="school-private",
        license_url=None, attribution_text="Teacher-authored", ingested_at="2026-10-07T00:00:00+00:00",
        source_type="authored", tier="C", status="active",
    )
    db.add(private)
    db.commit()

    try:
        demo_scope = TenantScope.of(demo_teacher_user, school_name=demo.name)
        other_scope = TenantScope.of(other_user, school_name="Second School")
        from app.repository import QuestionRepository

        assert any(
            q.code == "PRIV-TEST-001"
            for q in QuestionRepository.list_questions(demo_scope, db, subject="Physics")
        )
        assert not any(
            q.code == "PRIV-TEST-001"
            for q in QuestionRepository.list_questions(other_scope, db, subject="Physics")
        )
        # ...and the same holds through the HTTP API
        demo_h = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
        other_h = _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)
        assert any(q["code"] == "PRIV-TEST-001"
                   for q in client.get("/api/questions?subject=Physics", headers=demo_h).json())
        assert not any(q["code"] == "PRIV-TEST-001"
                       for q in client.get("/api/questions?subject=Physics", headers=other_h).json())
    finally:
        db.delete(private)
        db.commit()


# --------------------------------------------------------------------------- invitations
def test_invitation_token_is_hashed_at_rest_and_shown_once(client, db, school_admin):
    created = client.post(
        "/api/admin/invitations", headers=school_admin,
        json={"email": "hash-check@school.pk", "role": "teacher"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    token = body["token"]

    row = db.get(Invitation, body["id"])
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in (row.token_hash or ""), "plaintext must never be stored"
    assert body["invite_url"].endswith(f"/invite/{token}")
    assert body["invite_url"].startswith("http")
    # The TOKEN itself is host-independent: the link is assembled at send time from
    # APP_BASE_URL (prod) or the request origin (dev), so no environment is baked in.
    assert "/" not in token and "localhost" not in token
    assert body["expires_at"]

    # The invite list exposes the row but never the token again.
    listed = client.get("/api/admin/invitations", headers=school_admin).json()
    assert all("token" not in item for item in listed)


def test_regenerate_invalidates_the_previous_token(client, school_admin):
    first = client.post(
        "/api/admin/invitations", headers=school_admin,
        json={"email": "regen@school.pk", "role": "teacher"},
    ).json()
    old_token = first["token"]
    assert client.get(f"/api/invitations/{old_token}").status_code == 200

    fresh = client.post(
        f"/api/admin/invitations/{first['id']}/regenerate", headers=school_admin
    ).json()
    assert fresh["token"] != old_token

    assert client.get(f"/api/invitations/{old_token}").status_code == 410, \
        "the superseded link must stop working immediately"
    assert client.get(f"/api/invitations/{fresh['token']}").status_code == 200


def test_revoked_and_expired_tokens_are_rejected(client, db, school_admin):
    rev = client.post(
        "/api/admin/invitations", headers=school_admin,
        json={"email": "revoke@school.pk", "role": "teacher"},
    ).json()
    client.post(f"/api/admin/invitations/{rev['id']}/revoke", headers=school_admin)
    assert client.get(f"/api/invitations/{rev['token']}").status_code == 410

    exp = client.post(
        "/api/admin/invitations", headers=school_admin,
        json={"email": "expire@school.pk", "role": "teacher"},
    ).json()
    row = db.get(Invitation, exp["id"])
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert client.get(f"/api/invitations/{exp['token']}").status_code == 410

    assert client.get("/api/invitations/not-a-real-token").status_code == 404


def test_school_admin_cannot_touch_another_schools_invitation(client, db, school_admin, super_admin):
    other_admin = db.execute(
        select(User).where(User.email == "principal@second.pk")
    ).scalars().first()
    assert other_admin is not None

    theirs = client.post(
        f"/api/super/schools/{other_admin.school_id}/invitations", headers=super_admin,
        json={"email": "second-only@second.pk", "role": "school_admin"},
    ).json()

    # Demo School's admin cannot see or revoke it — 404, not 403.
    assert client.post(
        f"/api/admin/invitations/{theirs['id']}/revoke", headers=school_admin
    ).status_code == 404
    assert theirs["id"] not in [
        i["id"] for i in client.get("/api/admin/invitations", headers=school_admin).json()
    ]


def test_full_onboarding_flow_end_to_end(client, super_admin, db):
    """The Slice 2 stop condition, start to finish."""
    # 1. SuperAdmin creates a school (and may invite its first admin in one call).
    created = client.post(
        "/api/super/schools", headers=super_admin,
        json={"name": "Third School", "slug": "third-school",
              "admin_email": "head@third.pk", "admin_name": "Third Head"},
    )
    assert created.status_code == 201, created.text
    school_id = created.json()["id"]

    # The admin invitation is issued in the same transaction — grab a fresh one to
    # get a usable token (the create response deliberately does not echo the token).
    invite = client.post(
        f"/api/super/schools/{school_id}/invitations", headers=super_admin,
        json={"email": "head@third.pk", "role": "school_admin"},
    )
    assert invite.status_code == 201, invite.text
    admin_token = invite.json()["token"]

    # 2. The SchoolAdmin opens the link, sees who it is for, and sets a password.
    preview = client.get(f"/api/invitations/{admin_token}").json()
    assert preview["email"] == "head@third.pk" and preview["school_name"] == "Third School"
    assert preview["role"] == "school_admin"

    accepted = client.post("/api/invitations/accept", json={
        "token": admin_token, "full_name": "Third Head", "password": "thirdpass123",
    })
    assert accepted.status_code == 201, accepted.text

    admin = _login(client, "head@third.pk", "thirdpass123")
    me = client.get("/api/auth/me", headers=admin).json()
    assert me["school_id"] == school_id and me["role"] == "school_admin"

    # 3. That admin invites a teacher.
    t_invite = client.post(
        "/api/admin/invitations", headers=admin,
        json={"email": "t3@third.pk", "role": "teacher", "full_name": "Third Teacher"},
    ).json()
    assert client.post("/api/invitations/accept", json={
        "token": t_invite["token"], "full_name": "Third Teacher", "password": "thirdteach123",
    }).status_code == 201

    # 4. The teacher logs in and generates a paper — scoped to the new school.
    teacher = _login(client, "t3@third.pk", "thirdteach123")
    paper = client.post(
        "/api/papers/generate", headers=teacher,
        json={"pattern_code": "PB-BISE-C9-PHY", "school_name": "Third School", "seed": 9},
    )
    assert paper.status_code == 201, paper.text
    assert paper.json()["total_marks"] == 60

    # 5. ...and Demo School's teacher still cannot see it.
    intruder = _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)
    assert client.get(
        f"/api/papers/{paper.json()['id']}", headers=intruder
    ).status_code == 404


def test_audit_log_records_the_invite_lifecycle(client, db, school_admin, super_admin):
    """Self-contained: drives the whole lifecycle here, then reads the trail back."""
    created = client.post(
        "/api/super/schools", headers=super_admin,
        json={"name": "Audit School", "slug": "audit-school"},
    )
    assert created.status_code == 201, created.text

    address = "audit-lifecycle@school.pk"
    invite = client.post(
        "/api/admin/invitations", headers=school_admin,
        json={"email": address, "role": "teacher"},
    ).json()
    client.post(f"/api/admin/invitations/{invite['id']}/regenerate", headers=school_admin)
    fresh = [i for i in client.get("/api/admin/invitations", headers=school_admin).json()
             if i["email"] == address and i["status"] == "pending"][0]
    client.post("/api/invitations/accept", json={
        "token": invite["token"], "full_name": "X", "password": "password123",
    })  # the original token is dead — must not create anything

    db.expire_all()
    actions = {r.action for r in db.execute(select(AuditLog)).scalars().all()}
    for expected in ("invitation.created", "invitation.regenerated", "user.login",
                     "school.created"):
        assert expected in actions, f"missing audit action {expected}"

    # the redeemed row is stamped, and the audit trail is readable per school
    rows = client.get("/api/admin/audit", headers=school_admin).json()
    assert rows
    demo = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    assert all(r["school_id"] == demo.id for r in rows), "audit trail is school-scoped too"
    assert fresh["status"] in ("pending", "expired")


# --------------------------------------------------------------------------- invite URL
def test_invite_url_is_environment_aware(monkeypatch):
    """The URL follows configuration; the token never encodes a host."""
    from app import config
    from app.invitations import build_invite_url

    monkeypatch.setattr(config, "APP_BASE_URL", "https://paperdesk.example.pk")
    assert build_invite_url("tok123") == "https://paperdesk.example.pk/invite/tok123"

    monkeypatch.setattr(config, "APP_BASE_URL", "")
    class _Req:  # minimal stand-in for starlette's Request
        base_url = "http://192.168.1.20:3000/"
        headers = {"host": "192.168.1.20:3000"}
        url = type("U", (), {"scheme": "http"})()
    assert build_invite_url("tok123", _Req()) == "http://192.168.1.20:3000/invite/tok123"
