#!/usr/bin/env bash
# Browser tests against a TEST stack. The API runs on :8001 with a temporary database, and
# the UI on :3001 proxies to it. Nothing here touches dev.db, the dev API (:8000) or the
# dev UI (:3000). The temporary database is removed afterwards.
set -euo pipefail
BACKEND="$(cd "$(dirname "$0")/.." && pwd)"
FRONTEND="$BACKEND/../frontend"
TMP="$(mktemp -d /tmp/paperdesk_ui_XXXXXX)"
API_PID=""; UI_PID=""
cleanup() {
  [ -n "$UI_PID" ] && kill "$UI_PID" 2>/dev/null || true
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null || true
  rm -rf "$TMP"
}
trap cleanup EXIT

export PAPERDESK_TEST=1
export APP_ENV=test
export DATABASE_URL="sqlite:///$TMP/ui.db"

cd "$BACKEND"
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8001 > "$TMP/api.log" 2>&1 &
API_PID=$!

cd "$FRONTEND"
BACKEND_URL="http://127.0.0.1:8001" NEXT_DIST_DIR=".next-test" \
  ./node_modules/.bin/next dev -H 127.0.0.1 -p 3001 > "$TMP/ui.log" 2>&1 &
UI_PID=$!

for port in 8001 3001; do
  for _ in $(seq 1 120); do
    curl -s -o /dev/null "http://127.0.0.1:$port/" && break
    sleep 1
  done
done

# The review queue needs the SLO proposals. Seeding does not create them; the explicit
# `propose` step does, so the test stack runs it once against its own temporary database.
cd "$BACKEND"
python3 -m app.slo_tagging propose > "$TMP/propose.log" 2>&1

PAPERDESK_API_URL="http://127.0.0.1:8001" PAPERDESK_UI_URL="http://127.0.0.1:3001" \
  python3 -m pytest tests/test_ui_generator.py tests/test_ui_package_b.py \
  tests/test_ui_question_bank.py tests/test_ui_urdu_fonts.py -q "$@"
