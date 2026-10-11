"""Create-user command: a real account, real login, real audit row, and every refusal rule."""
from __future__ import annotations

import base64
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.create_user as cu
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, User
from app.security import verify_password


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _email(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@test.pk"


def _jwt_claims(token: str) -> dict:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))


def test_created_teacher_logs_in_with_a_jwt_carrying_role_and_school(client):
    email = _email("new-teacher")
    password = "a-strong-pass-" + uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        user = cu.create_user(db, email=email, full_name="New Teacher", role="teacher",
                              school="Demo School", password=password)
        user_id, school_id = user.id, user.school_id

    with SessionLocal() as db:
        stored = db.get(User, user_id)
        assert stored.hashed_password.startswith("$2"), "password must be a bcrypt hash"
        assert stored.hashed_password != password
        assert verify_password(password, stored.hashed_password)

    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    claims = _jwt_claims(body["access_token"])
    assert claims["role"] == "teacher"
    assert claims["school_id"] == school_id
    assert claims["email"] == email


def test_created_account_appears_in_audit_without_the_password(client):
    email = _email("audited")
    password = "audit-pass-" + uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        cu.create_user(db, email=email, full_name="Audited", role="student",
                       school="Second School", password=password)
    with SessionLocal() as db:
        rows = db.execute(select(AuditLog).where(AuditLog.action == "user.created")).scalars().all()
        mine = [r for r in rows if (r.detail or {}).get("email") == email]
        assert len(mine) == 1
        assert mine[0].detail == {"email": email, "role": "student", "via": "cli"}
        assert password not in json.dumps(mine[0].detail)


def test_refuses_duplicate_email_short_password_and_bad_school():
    email = _email("dup")
    with SessionLocal() as db:
        cu.create_user(db, email=email, full_name="First", role="teacher",
                       school="Demo School", password="long-enough-pass")
    with SessionLocal() as db:
        with pytest.raises(cu.CreateUserError, match="already exists"):
            cu.create_user(db, email=email.upper(), full_name="Second", role="teacher",
                           school="Demo School", password="long-enough-pass")
    with SessionLocal() as db:
        with pytest.raises(cu.CreateUserError, match="at least 10"):
            cu.create_user(db, email=_email("short"), full_name="Short", role="teacher",
                           school="Demo School", password="short")
    with SessionLocal() as db:
        with pytest.raises(cu.CreateUserError, match="no school matches"):
            cu.create_user(db, email=_email("noschool"), full_name="No School", role="teacher",
                           school="Nonexistent School", password="long-enough-pass")


def test_school_roles_need_a_school_and_super_admin_must_not_have_one():
    with SessionLocal() as db:
        with pytest.raises(cu.CreateUserError, match="needs --school"):
            cu.create_user(db, email=_email("orphan"), full_name="Orphan", role="teacher",
                           school=None, password="long-enough-pass")
    with SessionLocal() as db:
        with pytest.raises(cu.CreateUserError, match="belongs to no school"):
            cu.create_user(db, email=_email("super"), full_name="Super", role="super_admin",
                           school="Demo School", password="long-enough-pass")
    with SessionLocal() as db:
        u = cu.create_user(db, email=_email("platform"), full_name="Platform", role="super_admin",
                           school=None, password="long-enough-pass")
        assert u.school_id is None


def test_production_refuses_a_known_development_password(monkeypatch):
    monkeypatch.setattr(cu, "IS_PRODUCTION", True)
    with SessionLocal() as db:
        with pytest.raises(cu.CreateUserError, match="known development password"):
            cu.create_user(db, email=_email("prod"), full_name="Prod", role="teacher",
                           school="Demo School", password="physics123")
