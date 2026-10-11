#!/usr/bin/env bash
# Slice 1 dev server. Docker is unavailable in this sandbox -> SQLite + uvicorn.
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 "$@"
