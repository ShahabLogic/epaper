#!/usr/bin/env bash
# Rebuild the owner's dev database from the seed, in one command.
#   1. Moves the existing dev.db to backend/backups/ (nothing is deleted).
#   2. Applies every migration to a fresh database.
#   3. Seeds the demo world (development passwords; production never seeds this way).
#   4. Re-proposes the SLO tags with the classifier. Proposals stay PENDING or AMBIGUOUS;
#      nothing is committed, and no decision is recorded.
#   5. Verifies the result against the expected counts and fails loudly if they differ.
set -euo pipefail
BACKEND="$(cd "$(dirname "$0")/.." && pwd)"
cd "$BACKEND"
DEV="$BACKEND/dev.db"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p backups
for OLD in "$BACKEND/dev.db" "$BACKEND/slice1.db"; do
  if [ -f "$OLD" ]; then
    NAME="$(basename "$OLD" .db)"
    mv "$OLD" "backups/${NAME}_before_reset_$STAMP.db"
    echo "kept: backups/${NAME}_before_reset_$STAMP.db"
  fi
done
export APP_ENV=development
export DATABASE_URL="sqlite:///$DEV"
alembic upgrade head
python3 -m app.seed
python3 -m app.slo_tagging propose
python3 scripts/verify_dev_db.py
