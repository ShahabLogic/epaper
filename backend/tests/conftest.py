"""Test isolation (R-49). Read before changing anything in this file.

Two layers keep test data out of the owner's working database (dev.db):

1. Before any application module is imported, every test is pointed at a temporary database
   and PAPERDESK_TEST=1 is set. app/config.py refuses to start with PAPERDESK_TEST set and
   DATABASE_URL pointing at dev.db.
2. The file hash of dev.db is recorded when the session starts and checked when it ends. If
   the file changed, the session fails, even if every test passed.

The browser tests that drive a running server do NOT use dev.db either. They use a test server
on port 8001 with its own database (scripts/run_ui_tests.sh).
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
DEV_DB = BACKEND / "dev.db"

_TMP = tempfile.mkdtemp(prefix="paperdesk_test_")
os.environ["PAPERDESK_TEST"] = "1"
os.environ["APP_ENV"] = "test"
# R-19 / Postgres: the same suite can run against a throwaway Postgres database by setting
# PAPERDESK_TEST_DATABASE_URL. The dev database name is refused outright, whatever the dialect.
_TEST_DB_URL = os.getenv("PAPERDESK_TEST_DATABASE_URL") or f"sqlite:///{_TMP}/test.db"
_DEV_PG_NAMES = {"paperdesk", "paperdesk_dev"}
if _TEST_DB_URL.startswith("postgres"):
    _db_name = _TEST_DB_URL.rsplit("/", 1)[-1].split("?")[0]
    if _db_name in _DEV_PG_NAMES:
        raise RuntimeError(f"Refusing to run tests against the dev database {_db_name!r} (R-49).")
os.environ["DATABASE_URL"] = _TEST_DB_URL

_dev_hash_before: str | None = None


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pytest_sessionstart(session) -> None:  # noqa: ANN001
    global _dev_hash_before
    _dev_hash_before = _sha256(DEV_DB)


def pytest_sessionfinish(session, exitstatus) -> None:  # noqa: ANN001
    after = _sha256(DEV_DB)
    if after != _dev_hash_before:
        print("\nFAILED: dev.db changed during the test run. No test may write to dev.db (R-49).")
        session.exitstatus = 1
