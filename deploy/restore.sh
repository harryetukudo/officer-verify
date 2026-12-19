#!/bin/sh
# Restore a backup made by backup.sh into the running database. REPLACES current data.
#   deploy/restore.sh backups/verify-20270101-031500.dump
set -eu
cd "$(dirname "$0")/.."
file="${1:?usage: deploy/restore.sh <backup.dump>}"
[ -f "$file" ] || { echo "No such file: $file" >&2; exit 1; }
printf 'This replaces ALL data in the database with %s. Type RESTORE to continue: ' "$file"
read -r answer
[ "$answer" = "RESTORE" ] || { echo "Cancelled."; exit 1; }

docker compose stop web scheduler
# Restore as superuser; table ownership and the app role's grants come back from the dump.
docker compose exec -T db sh -c 'pg_restore -U postgres -d "$POSTGRES_DB" --clean --if-exists --exit-on-error' < "$file"
docker compose start web scheduler
docker compose exec -T web python manage.py verify_audit_chain
echo "Restore complete."
