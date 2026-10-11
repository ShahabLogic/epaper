#!/usr/bin/env bash
# Move the question bank from a SQLite file to Neon (or any PostgreSQL 16+ server).
#
#   NEON_DATABASE_URL='postgresql://USER:PASSWORD@ep-xxxx.region.aws.neon.tech/paperdesk?sslmode=require' \
#     scripts/migrate_sqlite_to_neon.sh [backend/dev.db]
#
# Use the DIRECT (non-pooled) Neon URL here; migrations do not work through a pooler.
# The source is only read. Nothing is written to it. The script stops at the first failed step.
#   1. Back up the source (copy + sha256) and run integrity_check on the copy.
#   2. Export the bank to JSON (bank, licences, curriculum); read-only.
#   3. alembic upgrade head on the target (schema plus the migration-carried drafts).
#   4. restore_bank.sh, insert-only: adds the approved and quarantined rows that migrations do not carry.
#   5. Verify: target counts must equal the export counts (questions, options, status split).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
SRC="${1:-backend/dev.db}"
TARGET="${NEON_DATABASE_URL:-${DATABASE_URL:-}}"
PY="$ROOT/backend/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"

[ -n "$TARGET" ] || { echo "set NEON_DATABASE_URL (direct, sslmode=require)" >&2; exit 2; }
[ -f "$SRC" ] || { echo "source SQLite file not found: $SRC" >&2; exit 2; }
case "$TARGET" in sqlite*) echo "target must be PostgreSQL, not SQLite" >&2; exit 2;; esac
SRC_ABS="$(cd "$(dirname "$SRC")" && pwd)/$(basename "$SRC")"
STAMP="$(date +%Y%m%d-%H%M%S)"
BK="$ROOT/backups/sqlite-pre-migrate-$STAMP.db"
mkdir -p "$ROOT/backups" "$ROOT/backend/exports"

echo "[1/5] backup and verify source"
cp "$SRC_ABS" "$BK"
sha_src="$(sha256sum "$SRC_ABS" | cut -c1-64)"; sha_bk="$(sha256sum "$BK" | cut -c1-64)"
[ "$sha_src" = "$sha_bk" ] || { echo "backup hash mismatch" >&2; exit 1; }
"$PY" - "$BK" <<'PYEOF'
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
r = c.execute("pragma integrity_check").fetchone()[0]
assert r == "ok", r
print("integrity_check ok")
PYEOF
echo "      source sha256 $sha_src  backup $BK"

echo "[2/5] export bank (read-only)"
"$PY" backend/scripts/export_bank.py --database-url "sqlite:///$SRC_ABS" --out-dir backend/exports --stamp "$STAMP" > "backups/export-$STAMP.log"
BANK="backend/exports/bank_$STAMP.json"
echo "      $BANK"

echo "[3/5] alembic upgrade head on target"
(cd backend && ALEMBIC_DATABASE_URL="$TARGET" .venv/bin/alembic upgrade head) 2>&1 | tail -3

echo "[4/5] insert-only restore (never updates or deletes)"
scripts/restore_bank.sh --bank "$BANK" --database-url "$TARGET" | "$PY" -c "import json,sys;d=json.load(sys.stdin);print({k:d[k] for k in ['inserted','already_present','updated','archived','options_written','school_missing_skipped']})"

echo "[5/5] verify counts against the export"
"$PY" - "$BANK" "$TARGET" "$ROOT/backend" <<'PYEOF'
import json, subprocess, sys
bank, target, backend = sys.argv[1], sys.argv[2], sys.argv[3]
exp = json.load(open(bank, encoding="utf-8"))
exp_counts = {"questions": len(exp["questions"]),
              "options": sum(len(q.get("options") or []) for q in exp["questions"])}
exp_status = {}
for q in exp["questions"]:
    exp_status[q["status"]] = exp_status.get(q["status"], 0) + 1
got = json.loads(subprocess.check_output([f"{backend}/.venv/bin/python", f"{backend}/scripts/bank_counts.py",
                                          "--database-url", target], text=True))
ok = (got["questions"] == exp_counts["questions"] and got["options"] == exp_counts["options"]
      and got["by_status"] == dict(sorted(exp_status.items())))
print(json.dumps({"export": {**exp_counts, "by_status": exp_status},
                  "target": {"questions": got["questions"], "options": got["options"],
                             "by_status": got["by_status"], "alembic_head": got["alembic_head"]},
                  "match": ok}, indent=2))
sys.exit(0 if ok else 1)
PYEOF
echo "migration finished. Backup: $BK"
