#!/usr/bin/env bash
# Restore the question bank from a bank export. Insert-only by default; --replace updates differing rows and
# ARCHIVES rows absent from the export (never a hard delete). Works on SQLite and PostgreSQL.
#
#   scripts/restore_bank.sh --bank exports/bank_20261011-094050.json --dry-run
#   DATABASE_URL=postgresql://... scripts/restore_bank.sh --bank exports/bank_20261011-094050.json
#   scripts/restore_bank.sh --bank exports/bank_....json --replace      # see backend/scripts/restore_bank.py
#
# Before any write the current bank is exported to backups/ (pre-restore-<stamp>.json).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${PAPERDESK_VENV:-$ROOT/backend/.venv}/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi
exec "$PY" backend/scripts/restore_bank.py "$@"
