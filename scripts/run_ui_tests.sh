#!/usr/bin/env bash
# Run the browser tests (backend/tests/test_ui_*.py) against a fresh temporary stack.
#
#   scripts/run_ui_tests.sh [pytest args...]        e.g.  scripts/run_ui_tests.sh tests/test_ui_package_b.py -q
#
# Stack, in order (each step must succeed before the next starts):
#   1. fresh temp database /tmp/ui_suite.db (never dev.db; app/config.py refuses it under PAPERDESK_TEST)
#   2. API on :8001 — startup seeds the demo world
#   3. the SLO proposal step (`python -m app.slo_tagging propose`) — seeding does NOT run it, so
#      without this step the review queue is empty and the SLO browser tests fail. Verified here:
#      the stack refuses to run unless the counts are 137 proposals (101 pending, 36 ambiguous).
#   4. frontend on :3001 pointed at :8001
#   5. pytest, with LD_LIBRARY_PATH set so Chromium finds the unpacked system libraries
#
# Both servers are stopped by PID when the script exits, success or failure.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
DB="/tmp/ui_suite.db"
API_PORT=8001
WEB_PORT=3001
LIBS="$HOME/.local/chromium-libs/usr/lib/x86_64-linux-gnu"
export LD_LIBRARY_PATH="$LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

API_PID=""
WEB_PID=""
# Each server is started as its own process group (setsid), and the whole group is killed on
# exit. Killing only the launcher PID is not enough: `next dev` forks a `next-server` child that
# keeps port 3001 bound after its parent dies, which made a later run refuse to start.
cleanup() {
  [ -n "$WEB_PID" ] && kill -- "-$WEB_PID" 2>/dev/null || true
  [ -n "$API_PID" ] && kill -- "-$API_PID" 2>/dev/null || true
  sleep 1
  [ -n "$WEB_PID" ] && kill -9 -- "-$WEB_PID" 2>/dev/null || true
  [ -n "$API_PID" ] && kill -9 -- "-$API_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT

wait_for() {  # wait_for <url> <seconds> <label>
  local url="$1" secs="$2" label="$3" i
  for ((i = 0; i < secs; i++)); do
    if curl -sf -o /dev/null "$url"; then return 0; fi
    sleep 1
  done
  echo "FAILED: $label did not answer at $url within ${secs}s" >&2
  return 1
}

for port in $API_PORT $WEB_PORT; do
  if (exec 3<>/dev/tcp/127.0.0.1/$port) 2>/dev/null; then
    echo "refusing: port $port is already in use. Stop the process holding it first." >&2
    exit 3
  fi
done

echo "== 1. fresh temp database: ${PAPERDESK_TEST_DATABASE_URL:-$DB}"
# R-19: PAPERDESK_TEST_DATABASE_URL runs the same stack on a throwaway Postgres database.
# The dev database name is refused outright (R-49).
if [ -n "${PAPERDESK_TEST_DATABASE_URL:-}" ]; then
  DB_URL="$PAPERDESK_TEST_DATABASE_URL"
  case "${DB_URL##*/}" in paperdesk|paperdesk_dev|paperdesk.db) echo "refusing: $DB_URL is a dev database" >&2; exit 3;; esac
else
  rm -f "$DB"
  DB_URL="sqlite:///$DB"
fi
export APP_ENV=test PAPERDESK_TEST=1 DATABASE_URL="$DB_URL"
[ -n "${PAPERDESK_TEST_DATABASE_URL:-}" ] && export PAPERDESK_TEST_DATABASE_URL

echo "== 2. API on :$API_PORT (seeds the demo world at startup)"
setsid bash -c "cd '$BACKEND' && exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port $API_PORT" \
   > /tmp/ui_suite_api.log 2>&1 &
API_PID=$!
wait_for "http://127.0.0.1:$API_PORT/api/config" 60 "API"

echo "== 3. SLO proposal step (required before any browser test)"
(cd "$BACKEND" && python3 -m app.slo_tagging propose)
python3 - "$DB_URL" <<'PY'
import sys
from sqlalchemy import create_engine, text
eng = create_engine(sys.argv[1])
class _Cur:
    def __init__(self, e): self.e = e
    def execute(self, q):
        with self.e.connect() as cn:
            return cn.execute(text(q))
c = _Cur(eng)
total = c.execute("select count(*) from slo_tag_proposals").fetchone()[0]
pending = c.execute("select count(*) from slo_tag_proposals where state='pending'").fetchone()[0]
ambiguous = c.execute("select count(*) from slo_tag_proposals where state='ambiguous'").fetchone()[0]
print(f"   proposals: {total} total, {pending} pending, {ambiguous} ambiguous")
if (total, pending, ambiguous) != (137, 101, 36):
    print("FAILED: expected 137 total (101 pending, 36 ambiguous)", file=sys.stderr)
    sys.exit(1)
PY

echo "== 4. frontend on :$WEB_PORT -> API :$API_PORT"
setsid bash -c "cd '$FRONTEND' && export BACKEND_URL='http://127.0.0.1:$API_PORT' NEXT_DIST_DIR=.next-ui-test && exec node_modules/.bin/next dev -H 0.0.0.0 -p $WEB_PORT" \
   > /tmp/ui_suite_web.log 2>&1 &
WEB_PID=$!
wait_for "http://127.0.0.1:$WEB_PORT/login" 180 "frontend"

echo "== 5. pytest"
cd "$BACKEND"
export PAPERDESK_UI_URL="http://127.0.0.1:$WEB_PORT" PAPERDESK_API_URL="http://127.0.0.1:$API_PORT"
if [ "$#" -eq 0 ]; then set -- tests/; fi
python3 -m pytest "$@"
