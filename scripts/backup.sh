#!/usr/bin/env bash
# Host-side backup of the production database, for cron on the server.
# The compose stack also runs a nightly backup inside the "backup" service (deploy/backup-loop.sh).
# Use this script when you want a backup at a time of your choosing, or to copy one off the host.
#
#   scripts/backup.sh                       # writes ./backups/paperdesk-<UTC>.dump and prunes old files
#   BACKUP_RETENTION_DAYS=14 scripts/backup.sh
#
# Example crontab entry (run as the user that owns the checkout, daily at 02:30 server time):
#   30 2 * * * cd /opt/paperdesk && scripts/backup.sh >> /var/log/paperdesk-backup.log 2>&1
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
ENV_FILE="${ENV_FILE:-deploy/.env.production}"
RET="${BACKUP_RETENTION_DAYS:-7}"
export BACKUP_UID="$(id -u)" BACKUP_GID="$(id -g)"   # the backup container writes as this user
COMPOSE=(docker compose -f docker-compose.prod.yml --env-file "$ENV_FILE")

mkdir -p backups
stamp="$(date -u +%Y%m%d-%H%M%S)"
out="backups/paperdesk-$stamp.dump"

# pg_dump runs inside the postgres container, so no client is needed on the host.
"${COMPOSE[@]}" exec -T postgres sh -c \
  'pg_dump --format=custom --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$out.partial"
mv "$out.partial" "$out"

# A dump that cannot be listed is not a backup.
"${COMPOSE[@]}" exec -T postgres sh -c 'pg_restore --list > /dev/null' < "$out" \
  || { echo "backup: $out failed verification" >&2; rm -f "$out"; exit 1; }

echo "backup: wrote and verified $out ($(wc -c < "$out") bytes)"
find backups -name 'paperdesk-*.dump' -mtime +"$RET" -print -delete | sed 's/^/backup: pruned /' || true
