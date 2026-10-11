#!/usr/bin/env bash
# First-run setup for a fresh checkout or an extracted bundle. Safe to re-run.
#
#   scripts/bootstrap.sh                       # dev: venv, npm packages, .env, dev database at head
#   scripts/bootstrap.sh --bank exports/bank_X.json   # also restore a bank export (insert-only)
#   scripts/bootstrap.sh --skip-npm            # no frontend packages (e.g. backend-only checks)
#   PAPERDESK_VENV=/path/to/venv scripts/bootstrap.sh # reuse an existing virtualenv
#
# Does NOT touch an existing backend/dev.db beyond `alembic upgrade head`, and never restores into
# backend/dev.db without PAPERDESK_ALLOW_DEV_DB_IMPORT=1 (see restore_bank.py).
# For production, follow DEPLOY.md instead.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BANK=""; SKIP_NPM=0
while [ $# -gt 0 ]; do
  case "$1" in
    --bank) BANK="$2"; shift 2;;
    --skip-npm) SKIP_NPM=1; shift;;
    -h|--help) sed -n '2,12p' "$0"; exit 0;;
    *) echo "unknown option $1" >&2; exit 2;;
  esac
done

say() { printf '\n== %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1 ($2)" >&2; exit 1; }; }

say "checking tools"
need python3 "Python 3.11+ required"
python3 -c 'import sys; assert sys.version_info >= (3, 11), sys.version' || { echo "Python 3.11+ required" >&2; exit 1; }
echo "python3 $(python3 -c 'import platform;print(platform.python_version())')"
HAVE_NODE=0
if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
  HAVE_NODE=1; echo "node $(node -v), npm $(npm -v)"
else
  echo "node/npm not found: the frontend will not be installed"
fi
command -v tesseract >/dev/null 2>&1 && echo "tesseract present (OCR tools available)" || echo "tesseract not found (OCR tools only; not needed to run)"

say "backend virtualenv"
VENV="${PAPERDESK_VENV:-$ROOT/backend/.venv}"
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install --quiet --upgrade pip
  "$VENV/bin/pip" install --quiet -r backend/requirements.txt -r backend/requirements-dev.txt
  echo "installed backend requirements into $VENV"
else
  echo "using $VENV"
fi
PY="$VENV/bin/python"

say "environment file"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "created .env from .env.example (development defaults; edit before any real use)"
else
  echo ".env exists; left unchanged"
fi

say "frontend packages"
if [ "$SKIP_NPM" = 0 ] && [ "$HAVE_NODE" = 1 ]; then
  if [ ! -d frontend/node_modules ]; then
    (cd frontend && npm ci --no-audit --no-fund)
  else
    echo "frontend/node_modules present"
  fi
else
  echo "skipped"
fi

say "database schema (alembic upgrade head)"
set -a; . "$ROOT/.env"; set +a
DEV_DB="$ROOT/backend/dev.db"
DEV_NEW=0
if [ -z "${DATABASE_URL:-}" ] && [ ! -f "$DEV_DB" ]; then DEV_NEW=1; fi
(cd backend && "$PY" -m alembic upgrade head) 2>&1 | tail -2

if [ -n "$BANK" ]; then
  say "restoring bank export (insert-only): $BANK"
  OUTF="$(mktemp)"
  # The dev.db guard in restore_bank.py protects the owner's database. Allow the import only into a
  # dev.db that this run has just created (a fresh checkout); an existing dev.db is never imported into.
  ALLOW=""
  [ "$DEV_NEW" = 1 ] && ALLOW=1
  PAPERDESK_ALLOW_DEV_DB_IMPORT="$ALLOW" PAPERDESK_VENV="$VENV" scripts/restore_bank.sh --bank "$BANK" > "$OUTF"
  "$PY" -c "import json,sys;d=json.load(open(sys.argv[1]));print({k:d[k] for k in ['inserted','already_present','updated','archived']})" "$OUTF"
  rm -f "$OUTF"
fi

say "counts"
"$PY" backend/scripts/bank_counts.py | tr -d '\n' | sed 's/  */ /g'; echo

cat <<MSG

Bootstrap finished.
  start both servers:   scripts/run_dev.sh
  backend only:         scripts/run_dev.sh --backend-only
  then open:            http://localhost:3000
MSG
