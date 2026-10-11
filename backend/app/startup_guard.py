"""Refuse to run production with the defaults this code ships with.

Three things are checked, and each one stops the process before it serves a request:

1. The JWT signing key is set, is not the development key, and is at least 32 characters.
   The development key is public (it is in the source), so anyone who knows it can mint a
   token for any account, including the platform admin.
2. Every seed password is set and is not one of the known development passwords.
3. No account in the database still verifies against a known development password. This is
   the case that matters when a database was seeded in development and then deployed.

Outside production every check is a no-op, so development and tests are unaffected.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DEV_JWT_SECRET, IS_PRODUCTION, JWT_SECRET, KNOWN_DEV_PASSWORDS


class UnsafeProductionConfig(RuntimeError):
    """Raised at startup. The message names the problem and the variable to set."""


def check_secrets() -> None:
    if not IS_PRODUCTION:
        return
    if not JWT_SECRET:
        raise UnsafeProductionConfig(
            "APP_ENV=production but JWT_SECRET is not set. Set JWT_SECRET to a random string "
            "of at least 32 characters."
        )
    if JWT_SECRET == DEV_JWT_SECRET or len(JWT_SECRET) < 32:
        raise UnsafeProductionConfig(
            "APP_ENV=production but JWT_SECRET is the development key or shorter than 32 "
            "characters. Set a random JWT_SECRET of at least 32 characters."
        )


def check_seed_passwords(passwords: dict[str, str]) -> None:
    """`passwords` maps each seed account's email to the password it would be created with."""
    if not IS_PRODUCTION:
        return
    for email, password in passwords.items():
        if not password:
            raise UnsafeProductionConfig(
                f"APP_ENV=production but no password is set for seed account {email}."
            )
        if password in KNOWN_DEV_PASSWORDS:
            raise UnsafeProductionConfig(
                f"APP_ENV=production and the password for seed account {email} is a known "
                "development password. Choose another."
            )


def check_database_url(url: str) -> None:
    """Production runs on PostgreSQL. SQLite is a development file, not a deployment target."""
    if not IS_PRODUCTION:
        return
    # Test-only escape hatch: the password tests boot production against a temporary SQLite file to
    # exercise the password checks. It needs PAPERDESK_TEST set as well, which no deployment sets.
    import os

    if url.startswith("sqlite") and os.getenv("PAPERDESK_TEST") and \
            os.getenv("PAPERDESK_TEST_ALLOW_SQLITE_PRODUCTION") == "1":
        return
    if url.startswith("sqlite"):
        raise UnsafeProductionConfig(
            "APP_ENV=production but DATABASE_URL is SQLite. Set DATABASE_URL to a PostgreSQL URL "
            "(for example postgresql://user:password@host/db?sslmode=require)."
        )


def expected_schema_head() -> str:
    """The newest migration in migrations/versions. Read from the files, not hard-coded."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from app.config import BASE_DIR

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    if not head:
        raise UnsafeProductionConfig("No migration head found in migrations/versions.")
    return head


def check_schema_at_head(conn) -> None:
    """Production never creates tables at startup. The schema must already be at the newest migration."""
    if not IS_PRODUCTION:
        return
    from sqlalchemy import text

    try:
        current = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 - no alembic_version table means no migrations have run
        current = None
    head = expected_schema_head()
    if current != head:
        raise UnsafeProductionConfig(
            f"The database schema is at {current!r} but this code needs {head!r}. Run the migrations "
            "first: scripts/migrate.sh (alembic upgrade head). The server will not start on an old schema."
        )


def check_database_passwords(db: Session) -> None:
    """Refuse to start if any account in this database still has a known development password."""
    if not IS_PRODUCTION:
        return
    from app.models import User
    from app.security import verify_password

    for user in db.execute(select(User)).scalars().all():
        for known in KNOWN_DEV_PASSWORDS:
            if verify_password(known, user.hashed_password):
                raise UnsafeProductionConfig(
                    f"APP_ENV=production but account {user.email} still has a known development "
                    "password. Change it before starting the server."
                )
