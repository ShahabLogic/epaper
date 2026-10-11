#!/bin/sh
# Nightly logical backup of the PaperDesk database, with rotation.
#   - writes /backups/paperdesk-<UTC timestamp>.dump (pg_dump custom format, verifiable with pg_restore -l)
#   - runs once a day at BACKUP_HOUR_UTC (default 02:00 UTC)
#   - deletes dumps older than BACKUP_RETENTION_DAYS (default 7)
set -eu
DIR=/backups
RET="${BACKUP_RETENTION_DAYS:-7}"
HOUR="${BACKUP_HOUR_UTC:-2}"
mkdir -p "$DIR"

seconds_until_next_run() {
  now=$(date -u +%s)
  target=$(date -u -d "today $HOUR:00" +%s)
  [ "$target" -le "$now" ] && target=$((target + 86400))
  echo $((target - now))
}

run_backup() {
  stamp=$(date -u +%Y%m%d-%H%M%S)
  out="$DIR/paperdesk-$stamp.dump"
  pg_dump --format=custom --no-owner --file="$out.partial"
  mv "$out.partial" "$out"
  echo "[backup] wrote $out ($(wc -c < "$out") bytes)"
  find "$DIR" -name 'paperdesk-*.dump' -mtime +"$RET" -print -delete | sed 's/^/[backup] pruned /'
}

echo "[backup] scheduled daily at ${HOUR}:00 UTC, keeping ${RET} days"
while true; do
  wait=$(seconds_until_next_run)
  echo "[backup] next run in ${wait}s"
  sleep "$wait"
  run_backup || echo "[backup] FAILED at $(date -u)"
done
