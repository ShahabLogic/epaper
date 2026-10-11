#!/usr/bin/env bash
# Run the API (uvicorn :8000) and the web app (Next.js dev :3000) together. Ctrl-C stops both.
#   scripts/run_dev.sh [--backend-only] [--frontend-only]
# Reads .env if present. The web app proxies /api to BACKEND_URL (default http://127.0.0.1:8000).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
RUN_BE=1; RUN_FE=1
for a in "$@"; do
  case "$a" in
    --backend-only) RUN_FE=0;;
    --frontend-only) RUN_BE=0;;
    *) echo "unknown option $a" >&2; exit 2;;
  esac
done
if [ -f .env ]; then set -a; . "$ROOT/.env"; set +a; fi
PY="${PAPERDESK_VENV:-$ROOT/backend/.venv}/bin/python"
if [ "$RUN_BE" = 1 ] && [ ! -x "$PY" ]; then
  echo "backend virtualenv not found at $PY. Run scripts/bootstrap.sh first (or set PAPERDESK_VENV)." >&2
  exit 1
fi

pids=()
cleanup() { for p in "${pids[@]:-}"; do kill "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap cleanup EXIT INT TERM

if [ "$RUN_BE" = 1 ]; then
  (cd backend && exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port 8000) &
  pids+=($!)
  echo "API: http://localhost:8000/api/health"
fi
if [ "$RUN_FE" = 1 ]; then
  [ -d frontend/node_modules ] || { echo "frontend/node_modules missing: run scripts/bootstrap.sh" >&2; exit 1; }
  (cd frontend && exec npm run dev -- -H 0.0.0.0 -p 3000) &
  pids+=($!)
  echo "Web: http://localhost:3000"
fi
# Stop everything as soon as one server exits, and report failure if that server failed.
status=0
wait -n || status=$?
exit "$status"
