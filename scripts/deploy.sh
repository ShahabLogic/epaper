#!/usr/bin/env bash
# Deploy or upgrade the PaperDesk production stack on this host.
#
#   scripts/deploy.sh                 # pull the latest code, build, migrate, start, health-check
#   SKIP_PULL=1 scripts/deploy.sh     # deploy the code already on disk (no git pull)
#   ENV_FILE=/secure/paperdesk.env scripts/deploy.sh
#
# Order matters: the new images are built first, the database is backed up and migrated with the
# NEW code, and only then do the new containers replace the old ones. If any step fails, the script stops
# with the old containers still running.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
ENV_FILE="${ENV_FILE:-deploy/.env.production}"
export BACKUP_UID="$(id -u)" BACKUP_GID="$(id -g)"   # the backup container writes as this user
COMPOSE=(docker compose -f docker-compose.prod.yml --env-file "$ENV_FILE")
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-30}"

die() { echo "deploy: $*" >&2; exit 1; }

[ -f "$ENV_FILE" ] || die "$ENV_FILE not found. Copy .env.example to deploy/.env.production and fill in every CHANGE ME."
command -v docker >/dev/null || die "docker is not installed."
docker compose version >/dev/null 2>&1 || die "docker compose plugin is not installed."

if [ "${SKIP_PULL:-0}" != "1" ]; then
  if [ -d .git ]; then
    echo "== git pull (fast-forward only)"
    git pull --ff-only
  else
    echo "== not a git checkout: skipping git pull (set SKIP_PULL=1 to silence this)"
  fi
fi

mkdir -p backups   # owned by this user; the backup container writes here as the same uid

echo "== 1. build the API and web images"
"${COMPOSE[@]}" build fastapi nextjs

echo "== 2. start the database and wait until it is healthy"
"${COMPOSE[@]}" up -d --wait postgres

echo "== 3a. back up the database before any migration (the restore point if this deploy goes wrong)"
ENV_FILE="$ENV_FILE" "$ROOT/scripts/backup.sh"

echo "== 3b. migrate the database with the NEW code (before the new containers start)"
"${COMPOSE[@]}" run --rm --no-deps fastapi alembic upgrade head

echo "== 4. start or replace every service"
"${COMPOSE[@]}" up -d --wait

echo "== 5. health check: /api/health must return 200 within ${HEALTH_TIMEOUT}s"
deadline=$((SECONDS + HEALTH_TIMEOUT))
until "${COMPOSE[@]}" exec -T fastapi python -c \
  "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)" \
  >/dev/null 2>&1; do
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "deploy: health check failed. Recent API logs:" >&2
    "${COMPOSE[@]}" logs --tail=60 fastapi >&2 || true
    die "the API is not healthy. Roll back: see docs/DEPLOYMENT.md §Rollback."
  fi
  sleep 2
done

if [ -n "${PUBLIC_HEALTH_URL:-}" ]; then
  echo "== 6. public health check: $PUBLIC_HEALTH_URL"
  CA_ARGS=()
  if [[ "$PUBLIC_HEALTH_URL" == https://localhost/* ]]; then
    # localhost gets Caddy's internal CA, which the host does not trust. Fetch that root from the
    # container and verify against it, so TLS is still checked rather than skipped.
    CA_FILE="$(mktemp)"
    trap 'rm -f "$CA_FILE"' EXIT
    "${COMPOSE[@]}" exec -T caddy cat /data/caddy/pki/authorities/local/root.crt > "$CA_FILE" \
      || die "could not read Caddy's local root CA from the caddy container."
    CA_ARGS=(--cacert "$CA_FILE")
  fi
  curl -fsS --max-time 15 "${CA_ARGS[@]}" "$PUBLIC_HEALTH_URL" >/dev/null \
    || die "public health check failed (Caddy, DNS or certificate)."
fi

echo "== deployed. API healthy. Running images:"
"${COMPOSE[@]}" images
