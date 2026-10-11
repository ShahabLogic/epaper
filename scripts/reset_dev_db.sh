#!/usr/bin/env bash
# Rebuild backend/dev.db to the pristine seed state.
#
#   1. refuses to run in production, or while the dev API (port 8000) holds the file open;
#   2. moves the current dev.db to backend/backups/ (timestamped, never deleted) and logs it;
#   3. builds the schema with alembic (head), seeds the demo world, runs the SLO proposal step;
#   4. checks the result against the expected counts and exits non-zero on any mismatch.
#
# Only this script resets dev.db. Tests never open it (backend/tests/conftest.py refuses).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
DEV_DB="$BACKEND/dev.db"
BACKUPS="$BACKEND/backups"
LOG="$BACKUPS/reset_log.txt"

if [ "${APP_ENV:-development}" = "production" ]; then
  echo "refusing: APP_ENV=production. This script only resets the development database." >&2
  exit 2
fi
if (exec 3<>/dev/tcp/127.0.0.1/8000) 2>/dev/null; then
  echo "refusing: something is listening on port 8000 (the dev API may hold dev.db open)." >&2
  echo "Stop the API server, then run this script again." >&2
  exit 3
fi

mkdir -p "$BACKUPS"
TS="$(date +%Y%m%d-%H%M%S)"
if [ -f "$DEV_DB" ]; then
  OLD_SHA="$(sha256sum "$DEV_DB" | cut -c1-16)"
  mv "$DEV_DB" "$BACKUPS/dev_before_reset_$TS.db"
  echo "$(date -Is) RESET dev.db moved to backups/dev_before_reset_$TS.db (sha256 $OLD_SHA)" >> "$LOG"
  echo "previous dev.db kept at backups/dev_before_reset_$TS.db"
fi

export DATABASE_URL="sqlite:///$DEV_DB"
export ALEMBIC_DATABASE_URL="$DATABASE_URL"
cd "$BACKEND"

echo "== migrations to head"
python3 -m alembic upgrade head

echo "== seed (development accounts and bank)"
python3 - <<'PY'
from app.database import SessionLocal
from app.seed import seed_all
with SessionLocal() as db:
    print(seed_all(db))
PY

echo "== SLO tag proposals (proposes only; nothing is committed)"
python3 -m app.slo_tagging propose

echo "== verify against the expected pristine state"
python3 - "$DEV_DB" <<'PY'
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
q = lambda sql: c.execute(sql).fetchone()[0]
checks = {
    "questions": (q("select count(*) from questions"), 149),
    "proposals_total": (q("select count(*) from slo_tag_proposals"), 137),
    "proposals_pending": (q("select count(*) from slo_tag_proposals where state='pending'"), 101),
    "proposals_ambiguous": (q("select count(*) from slo_tag_proposals where state='ambiguous'"), 36),
    "proposals_committed": (q("select count(*) from slo_tag_proposals where committed_at is not null"), 0),
    "papers": (q("select count(*) from papers"), 0),
    "schools": (q("select count(*) from schools"), 2),
    "users": (q("select count(*) from users"), 6),
    "purges": (q("select count(*) from source_purges"), 0),
    "tier_b_enabled_schools": (q("select count(*) from schools where enable_tier_b_pool=1"), 0),
}
bad = {k: v for k, v in checks.items() if v[0] != v[1]}
for k, (got, want) in checks.items():
    print(f"  {'ok  ' if got == want else 'BAD '} {k:24} {got:>4}  (expected {want})")
version = c.execute("select version_num from alembic_version").fetchone()[0]
print(f"  alembic head: {version}")
sys.exit(1 if bad else 0)
PY
echo "dev.db reset complete."
