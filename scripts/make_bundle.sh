#!/usr/bin/env bash
# Build a code bundle for handover or deployment. Excludes secrets, databases, backups, the board-sourced
# data, dependency folders and build output. Prints what was excluded and checks the result.
#
#   scripts/make_bundle.sh            -> bundles/paperdesk-<stamp>.tar.gz
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUTDIR="$ROOT/bundles"
OUT="$OUTDIR/paperdesk-$STAMP.tar.gz"
mkdir -p "$OUTDIR"
LIST="$(mktemp)"
trap 'rm -f "$LIST"' EXIT

# Prune rules. Each name is excluded wherever it appears. ".env.example" is the one env file kept.
find . \( \
    -name node_modules -o -name .venv -o -name venv -o -name '.next*' -o -name __pycache__ \
    -o -name .pytest_cache -o -name .ruff_cache -o -name .mypy_cache -o -name .git \
    -o -name '.env*' ! -name '.env.example' \
    -o -name '*.db' -o -name '*.db-journal' -o -name '*.sqlite' -o -name '*.sqlite3' -o -name '*.dump' \
    -o -name '*.pdf' -o -name '*.tsbuildinfo' -o -name '.npm_ci.log' -o -name '.next_build.log' \
    -o -name .cache -o -name .config -o -name .npm -o -name .local -o -name .arena \
    -o -name .sudo_as_admin_successful -o -name bundles \
  \) -prune -o \
  \( -path ./backups -o -path ./backend/backups -o -path ./backend/exports \
     -o -path ./data/raw -o -path ./data/ocr -o -path ./data/processed \
     -o -path ./frontend/out -o -path ./dist -o -path ./build -o -path ./coverage \) -prune -o \
  -type f -print > "$LIST"

sed -i 's#^\./##' "$LIST"
COUNT="$(wc -l < "$LIST")"

# Safety checks: refuse to build if a forbidden file slipped through.
BAD="$(grep -E '(^|/)\.env($|\.)' "$LIST" | grep -vE '(^|/)\.env\.example$' || true)"
BAD="$BAD$(grep -E '\.(db|sqlite3?|dump|pdf)$' "$LIST" || true)"
BAD="$BAD$(grep -E '^(data/raw|data/ocr|data/processed|backups|backend/backups|backend/exports)/' "$LIST" || true)"
if [ -n "$BAD" ]; then
  echo "forbidden files would be bundled:" >&2; echo "$BAD" >&2; exit 1
fi

tar -czf "$OUT" --transform 's,^,paperdesk/,' -T "$LIST"

echo "bundle: $OUT"
echo "files:  $COUNT"
echo "size:   $(du -h "$OUT" | cut -f1)"
echo "excluded (by rule): node_modules, .venv, .next*, __pycache__, *.db, *.pdf, .env* (except .env.example),"
echo "                    backups/, backend/backups/, backend/exports/, data/raw/, data/ocr/, data/processed/,"
echo "                    bundles/, .cache/, .config/, .npm/, .local/, .arena/"
