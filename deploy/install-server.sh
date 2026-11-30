#!/usr/bin/env bash
set -euo pipefail

DOMAIN="task.manager-sl.ru"
RELEASE_ARCHIVE="${1:-/tmp/elite-task-release.tar.gz}"
RELEASE_ID="$(date -u +%Y%m%dT%H%M%SZ)"
RELEASE_DIR="/opt/elite-task/releases/$RELEASE_ID"

if [[ "$EUID" -ne 0 ]]; then
  echo "Run with sudo" >&2
  exit 1
fi
if [[ ! -f "$RELEASE_ARCHIVE" ]]; then
  echo "Release archive not found: $RELEASE_ARCHIVE" >&2
  exit 1
fi

id elite-task >/dev/null 2>&1 || useradd --system --home /var/lib/elite-task --shell /usr/sbin/nologin elite-task
install -d -m 755 /opt/elite-task/releases "$RELEASE_DIR" /var/www/elite-task
install -d -m 750 -o elite-task -g elite-task /var/lib/elite-task /var/lib/elite-task/uploads /var/log/elite-task
install -d -m 700 /var/backups/elite-task
install -d -m 750 -o root -g elite-task /etc/elite-task
tar -xzf "$RELEASE_ARCHIVE" -C "$RELEASE_DIR"
chown -R root:root "$RELEASE_DIR"

DB_PASSWORD="$(openssl rand -hex 24)"
JWT_SECRET="$(openssl rand -hex 48)"
# Initial bootstrap only: existing database/role must cause a safe failure.
# Never reset production data as part of installation.
runuser -u postgres -- psql -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE elite_task LOGIN PASSWORD '$DB_PASSWORD';
CREATE DATABASE elite_task OWNER elite_task ENCODING 'UTF8';
SQL

# Keep application objects in the conventional public schema. PostgreSQL's
# one-argument CREATE SCHEMA form would otherwise create a schema named after
# the role and make operational queries unnecessarily surprising.
runuser -u postgres -- psql -v ON_ERROR_STOP=1 -d elite_task <<SQL
DROP SCHEMA public CASCADE;
CREATE SCHEMA public AUTHORIZATION elite_task;
SQL

cat > /etc/elite-task/elite-task.env <<ENV
APP_NAME="Elite Task API"
ENVIRONMENT=production
DATABASE_URL=postgresql+asyncpg://elite_task:$DB_PASSWORD@127.0.0.1/elite_task
JWT_SECRET=$JWT_SECRET
JWT_EXPIRE_MINUTES=1440
WS_TICKET_EXPIRE_SECONDS=60
CORS_ORIGINS=https://$DOMAIN
AUTO_SEED=false
ALLOW_REGISTRATION=false
LOGIN_MAX_ATTEMPTS=5
LOGIN_WINDOW_SECONDS=900
UPLOAD_DIR=/var/lib/elite-task/uploads
MAX_UPLOAD_MB=20
ENV
chown root:elite-task /etc/elite-task/elite-task.env
chmod 640 /etc/elite-task/elite-task.env

python3 -m venv /opt/elite-task/venv
/opt/elite-task/venv/bin/pip install --disable-pip-version-check --no-cache-dir -r "$RELEASE_DIR/apps/api/requirements.txt"
ln -sfn "$RELEASE_DIR" /opt/elite-task/current

set -a
source /etc/elite-task/elite-task.env
set +a
cd /opt/elite-task/current/apps/api
/opt/elite-task/venv/bin/alembic upgrade head

find /var/www/elite-task -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
cp -a "$RELEASE_DIR/dist-web/." /var/www/elite-task/
chown -R www-data:www-data /var/www/elite-task

install -m 644 "$RELEASE_DIR/deploy/elite-task.service" /etc/systemd/system/elite-task.service
install -m 644 "$RELEASE_DIR/deploy/nginx-task.manager-sl.ru.conf" /etc/nginx/sites-available/elite-task
ln -sfn /etc/nginx/sites-available/elite-task /etc/nginx/sites-enabled/elite-task
rm -f /etc/nginx/sites-enabled/default
install -m 750 "$RELEASE_DIR/deploy/backup-elite-task.sh" /usr/local/sbin/backup-elite-task
install -m 644 "$RELEASE_DIR/deploy/elite-task-backup.service" /etc/systemd/system/elite-task-backup.service
install -m 644 "$RELEASE_DIR/deploy/elite-task-backup.timer" /etc/systemd/system/elite-task-backup.timer
install -m 644 "$RELEASE_DIR/deploy/elite-task-overdue.service" /etc/systemd/system/elite-task-overdue.service
install -m 644 "$RELEASE_DIR/deploy/elite-task-overdue.timer" /etc/systemd/system/elite-task-overdue.timer

nginx -t
systemctl daemon-reload
systemctl enable --now postgresql nginx fail2ban elite-task elite-task-backup.timer elite-task-overdue.timer

ufw allow OpenSSH >/dev/null
ufw allow 'Nginx Full' >/dev/null
ufw --force enable >/dev/null

cd /opt/elite-task/current/apps/api
/opt/elite-task/venv/bin/python -m app.cli bootstrap-owner \
  --email admin@manager-sl.ru \
  --full-name "Владелец Elite Task"

rm -f "$RELEASE_ARCHIVE"
echo "RELEASE_ID=$RELEASE_ID"
