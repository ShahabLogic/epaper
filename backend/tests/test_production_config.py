"""MEGA production turn Phases 4 and 7: database URLs and the production startup refusals.

Pure functions only (no server, no dev.db). The subprocess start-up tests live in test_auth_hardening.py.
"""
import pytest

from app import startup_guard
from app.config import DEV_JWT_SECRET
from app.db_url import is_postgres, is_sqlite, normalize_database_url


@pytest.mark.parametrize("raw,expected", [
    ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("postgresql://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("  postgres://u:p@host/db  ", "postgresql+psycopg://u:p@host/db"),
    ("sqlite:////tmp/x.db", "sqlite:////tmp/x.db"),
])
def test_scheme_is_rewritten_to_psycopg(raw, expected):
    assert normalize_database_url(raw) == expected


def test_sslmode_require_is_kept_as_given():
    url = "postgresql://u:p@ep-x.neon.tech/db?sslmode=require"
    assert normalize_database_url(url) == "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require"


def test_production_adds_sslmode_require_when_missing():
    out = normalize_database_url("postgres://u:p@host/db", app_env="production")
    assert out == "postgresql+psycopg://u:p@host/db?sslmode=require"


def test_production_respects_an_explicit_sslmode():
    out = normalize_database_url("postgres://u:p@host/db?sslmode=disable", app_env="production")
    assert out.endswith("?sslmode=disable")


def test_development_does_not_add_sslmode():
    assert normalize_database_url("postgres://u:p@localhost/db") == "postgresql+psycopg://u:p@localhost/db"


def test_dialect_helpers():
    assert is_postgres("postgresql+psycopg://x") and not is_postgres("sqlite:///x.db")
    assert is_sqlite("sqlite:///x.db") and not is_sqlite("postgresql://x")


def test_production_refuses_a_sqlite_database(monkeypatch):
    monkeypatch.setattr(startup_guard, "IS_PRODUCTION", True)
    monkeypatch.delenv("PAPERDESK_TEST_ALLOW_SQLITE_PRODUCTION", raising=False)
    with pytest.raises(startup_guard.UnsafeProductionConfig, match="DATABASE_URL is SQLite"):
        startup_guard.check_database_url("sqlite:////tmp/dev.db")
    startup_guard.check_database_url("postgresql+psycopg://u:p@host/db?sslmode=require")   # allowed


def test_development_accepts_sqlite(monkeypatch):
    monkeypatch.setattr(startup_guard, "IS_PRODUCTION", False)
    startup_guard.check_database_url("sqlite:////tmp/dev.db")


def test_production_refuses_the_default_jwt_secret(monkeypatch):
    monkeypatch.setattr(startup_guard, "IS_PRODUCTION", True)
    monkeypatch.setattr(startup_guard, "JWT_SECRET", DEV_JWT_SECRET)
    with pytest.raises(startup_guard.UnsafeProductionConfig, match="development key"):
        startup_guard.check_secrets()


def test_expected_head_is_read_from_the_migrations():
    assert startup_guard.expected_schema_head() == "0021_class_policy_tags"


def test_schema_check_refuses_an_old_revision(monkeypatch):
    import sqlalchemy as sa

    monkeypatch.setattr(startup_guard, "IS_PRODUCTION", True)
    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE alembic_version (version_num VARCHAR(64))"))
        conn.execute(sa.text("INSERT INTO alembic_version VALUES ('0019_mt6_auto_open_drafts')"))
        with pytest.raises(startup_guard.UnsafeProductionConfig, match="needs '0021_class_policy_tags'"):
            startup_guard.check_schema_at_head(conn)
