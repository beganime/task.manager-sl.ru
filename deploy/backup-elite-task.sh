#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR=/var/backups/elite-task
UPLOAD_DIR=/var/lib/elite-task/uploads
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
install -d -m 700 "$BACKUP_DIR"

sudo -u postgres pg_dump --format=custom elite_task > "$BACKUP_DIR/database-$STAMP.dump"
find "$BACKUP_DIR" -type f -name 'database-*.dump' -mtime +7 -delete

if [[ "$(date -u +%u)" == "7" && -d "$UPLOAD_DIR" ]]; then
  tar -C "$UPLOAD_DIR" -czf "$BACKUP_DIR/uploads-$STAMP.tar.gz" .
  find "$BACKUP_DIR" -type f -name 'uploads-*.tar.gz' -mtime +28 -delete
fi
