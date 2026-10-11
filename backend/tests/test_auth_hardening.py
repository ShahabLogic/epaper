"""Auth and environment hardening (owner report: dummy login, no auth, no data; R-49).

Each production test starts the real app in a subprocess with APP_ENV=production, so the
refusal is tested the way an operator would meet it: the process must not come up.
"""
from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

BACKEND = Path(__file__).resolve().parents[1]
DEV_DB = BACKEND / "dev.db"
STRONG_SECRET = "x" * 40  # 40 random-looking characters, not the development key
SEED_USERS = ["super@paperdesk.pk", "principal@school.pk", "teacher@school.pk",
              "student@school.pk", "principal@second.pk", "teacher@second.pk"]


def _run_app(db_path: Path, **env: str) -> subprocess.CompletedProcess:
    """Start the application exactly as uvicorn would: lifespan included."""
    base = {k: v for k, v in os.environ.items()
            if k not in ("JWT_SECRET", "SUPER_ADMIN_PASSWORD", "SCHOOL_ADMIN_PASSWORD",
                         "SLICE1_TEACHER_PASSWORD", "STUDENT_PASSWORD", "OTHER_TEACHER_PASSWORD",
                         "APP_ENV")}
    base.update({"PAPERDESK_TEST": "1", "DATABASE_URL": f"sqlite:///{db_path}"})
    base.update(env)
    code = ("from fastapi.testclient import TestClient\n"
            "from app.main import app\n"
            "with TestClient(app) as c:\n"
            "    print('STARTED', c.get('/api/health').status_code)\n")
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=base,
                          capture_output=True, text=True, timeout=180)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_environment_isolation(tmp_path):
    """Tests run on a temporary database, and the config refuses to open dev.db under test."""
    from app.config import DATABASE_URL
    assert os.environ["PAPERDESK_TEST"] == "1"
    assert str(DEV_DB) not in DATABASE_URL, "tests must not run against dev.db"
    # The guard itself: pointing a test process at dev.db must fail at import.
    env = {**os.environ, "PAPERDESK_TEST": "1", "DATABASE_URL": f"sqlite:///{DEV_DB}"}
    r = subprocess.run([sys.executable, "-c", "import app.config"], cwd=BACKEND, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode != 0
    assert "must never open dev.db" in r.stderr


def test_login_rejects_bad_credentials(client):
    wrong = client.post("/api/auth/login", json={"email": "teacher@school.pk",
                                                 "password": "not-the-password"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@nowhere.pk",
                                                   "password": "anything"})
    assert wrong.status_code == 401
    assert unknown.status_code == 401
    # Same message for both: the form must not reveal which emails exist.
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert "token" not in wrong.text.lower()


def test_no_dev_mode_bypass(client):
    """Every protected route answers 401 without a token, and no bypass switch exists in code."""
    for path in ["/api/papers", "/api/questions/page?limit=1", "/api/questions/bloom",
                 "/api/admin/analytics", "/api/admin/duplicates", "/api/super/purges"]:
        r = client.get(path)
        assert r.status_code == 401, f"{path} answered {r.status_code} without a token"
    flags = re.compile(r"DEV_MODE|AUTO_LOGIN|SKIP_AUTH|BYPASS_AUTH|MOCK_USER|NO_AUTH")
    hits = [str(p) for p in (BACKEND / "app").rglob("*.py") if flags.search(p.read_text())]
    assert hits == [], f"auth bypass switches found: {hits}"


def test_demo_accounts_offered_only_in_development(client, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "DEMO_ACCOUNTS_ENABLED", True)
    assert len(client.get("/api/config").json()["demo_accounts"]) == 4
    monkeypatch.setattr(cfg, "DEMO_ACCOUNTS_ENABLED", False)
    body = client.get("/api/config").json()
    assert body["demo_accounts"] == [], "a non-development server must not offer demo credentials"
    assert "physics123" not in client.get("/api/config").text


def _stamp_head(db_path: Path) -> None:
    """A production database is built by migrations, so it carries an alembic_version row. The dev
    start above builds tables straight from the models, so record the head the way `alembic upgrade
    head` would (Phase 7: production refuses a schema that is not at head)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    os.environ["ALEMBIC_DATABASE_URL"] = f"sqlite:///{db_path}"
    try:
        command.stamp(cfg, "head")
    finally:
        os.environ.pop("ALEMBIC_DATABASE_URL", None)


def test_production_refuses_default_passwords(tmp_path):
    """Seed in development, then start production on the same database: the default passwords
    are still there, so the process must refuse to come up."""
    db = tmp_path / "shared.db"
    assert "STARTED 200" in _run_app(db, APP_ENV="development").stdout
    _stamp_head(db)
    r = _run_app(db, APP_ENV="production", JWT_SECRET=STRONG_SECRET, PAPERDESK_TEST_ALLOW_SQLITE_PRODUCTION="1")
    assert r.returncode != 0, r.stdout
    assert "known development password" in r.stderr
    assert "STARTED" not in r.stdout


def test_production_starts_once_passwords_are_rotated(tmp_path):
    import bcrypt
    db = tmp_path / "rotated.db"
    assert "STARTED 200" in _run_app(db, APP_ENV="development").stdout
    conn = sqlite3.connect(db)
    for email in SEED_USERS:
        new = bcrypt.hashpw(f"rotated-{email}-Q7x!".encode(), bcrypt.gensalt()).decode()
        conn.execute("UPDATE users SET hashed_password=? WHERE email=?", (new, email))
    conn.commit()
    conn.close()
    _stamp_head(db)
    r = _run_app(db, APP_ENV="production", JWT_SECRET=STRONG_SECRET, PAPERDESK_TEST_ALLOW_SQLITE_PRODUCTION="1")
    assert r.returncode == 0, r.stderr[-800:]
    assert "STARTED 200" in r.stdout


def test_production_refuses_missing_or_development_jwt_secret(tmp_path):
    db = tmp_path / "secret.db"
    r = _run_app(db, APP_ENV="production", JWT_SECRET="")
    assert r.returncode != 0 and "JWT_SECRET is not set" in r.stderr
    from app.config import DEV_JWT_SECRET
    r = _run_app(db, APP_ENV="production", JWT_SECRET=DEV_JWT_SECRET)
    assert r.returncode != 0 and "development key" in r.stderr


def test_production_seed_command_refuses_default_passwords(tmp_path):
    env = {**os.environ, "PAPERDESK_TEST": "1", "APP_ENV": "production",
           "DATABASE_URL": f"sqlite:///{tmp_path / 'seedcmd.db'}", "JWT_SECRET": STRONG_SECRET,
           "SUPER_ADMIN_PASSWORD": "super123", "SCHOOL_ADMIN_PASSWORD": "Strong-admin-2026!",
           "SLICE1_TEACHER_PASSWORD": "Strong-teacher-2026!", "STUDENT_PASSWORD": "Strong-student-2026!",
           "OTHER_TEACHER_PASSWORD": "Strong-other-2026!"}
    r = subprocess.run([sys.executable, "-m", "app.seed"], cwd=BACKEND, env=env,
                       capture_output=True, text=True, timeout=180)
    assert r.returncode != 0 and "known development password" in r.stderr
