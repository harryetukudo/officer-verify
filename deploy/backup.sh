#!/bin/sh
# Back up the database to ./backups/verify-YYYYmmdd-HHMMSS.dump (PostgreSQL custom format).
# Run daily from the host's cron, for example:
#   15 3 * * * cd /srv/officer-verify && deploy/backup.sh
# Then copy ./backups somewhere off this server, encrypted. This script never deletes
# old backups: decide a retention period (at least 30 days off-server) and prune by hand
# or with your backup tool.
set -eu
cd "$(dirname "$0")/.."
mkdir -p backups
chmod 700 backups
out="backups/verify-$(date -u +%Y%m%d-%H%M%S).dump"
docker compose exec -T db sh -c 'pg_dump -U postgres -d "$POSTGRES_DB" --format=custom' > "$out.partial"
mv "$out.partial" "$out"
chmod 600 "$out"
echo "Backup written: $out ($(du -h "$out" | cut -f1))"
