"""Print the bank's counts for any database (SQLite or PostgreSQL). Read-only.

    python scripts/bank_counts.py --database-url postgresql://...   (or set DATABASE_URL)
Prints JSON: questions, options, by status, us-benchmark, primary pool, needs passage, audit rows, alembic head.
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import sqlalchemy as sa  # noqa: E402

from app.db_url import normalize_database_url  # noqa: E402


def counts(url: str) -> dict:
    eng = sa.create_engine(normalize_database_url(url, app_env=os.getenv("APP_ENV", "development")))
    with eng.connect() as c:
        q = lambda s: c.execute(sa.text(s)).scalar()  # noqa: E731
        status = dict(c.execute(sa.text("SELECT status, COUNT(*) FROM questions GROUP BY status")).all())
        out = {
            "questions": q("SELECT COUNT(*) FROM questions"),
            "options": q("SELECT COUNT(*) FROM question_options"),
            "by_status": dict(sorted(status.items())),
            "us_benchmark": q("SELECT COUNT(*) FROM questions WHERE "
                              "CAST(tags AS VARCHAR) LIKE '%us-benchmark%'") if eng.dialect.name == "postgresql"
            else q("SELECT COUNT(*) FROM questions WHERE json_extract(tags, '$.curriculum_scope') = 'us-benchmark'"),
            "audit_rows": q("SELECT COUNT(*) FROM audit_log"),
            "alembic_head": q("SELECT version_num FROM alembic_version"),
        }
    eng.dispose()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", default=os.getenv("ALEMBIC_DATABASE_URL") or os.getenv("DATABASE_URL") or f"sqlite:///{HERE / 'dev.db'}")
    a = ap.parse_args()
    if not a.database_url:
        ap.error("set --database-url or DATABASE_URL")
    print(json.dumps(counts(a.database_url), indent=2, ensure_ascii=False))
