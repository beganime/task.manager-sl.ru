#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="/opt/sl-system/backups/elite-task-integration-20261108"
ENV_FILE="/opt/sl-system/manager/.env"
OUTPUT="$BACKUP_DIR/manager-db-before.sql"

install -d -m 700 "$BACKUP_DIR"
docker run --rm --env-file "$ENV_FILE" postgres:18-alpine \
  sh -c 'PGPASSWORD="$DB_PASSWORD" pg_dump -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$DB_NAME"' \
  > "$OUTPUT"
chmod 600 "$OUTPUT"
test -s "$OUTPUT"
sha256sum "$OUTPUT"
