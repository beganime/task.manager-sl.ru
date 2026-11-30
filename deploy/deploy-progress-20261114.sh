#!/usr/bin/env bash
set -euo pipefail

release="/opt/elite-task/releases/20261114T-progress"
backup="/var/backups/elite-task/20261114T-progress"
archive="/tmp/elite-task-release-20261114-progress.tar.gz"

test -f "$archive"
mkdir -p "$release" "$backup"

if [[ "$(readlink -f /opt/elite-task/current)" != "$release" ]]; then
  cp -a /opt/elite-task/current/. "$release/"
fi
tar -xzf "$archive" -C "$release"
chown -R elite-task:elite-task "$release"

if [[ ! -f "$backup/elite_task.sql.gz" ]]; then
  cp -a /var/www/elite-task "$backup/web"
  runuser -u postgres -- pg_dump elite_task | gzip > "$backup/elite_task.sql.gz"
fi

set -a
source /etc/elite-task/elite-task.env
set +a
export HOME=/var/lib/elite-task
runuser -u elite-task --preserve-environment -- \
  /bin/bash -c "cd '$release/apps/api' && /opt/elite-task/venv/bin/alembic upgrade head"

ln -sfn "$release" /opt/elite-task/current
systemctl restart elite-task.service

for _ in 1 2 3 4 5 6; do
  if curl -fsS http://127.0.0.1:8000/health > /tmp/elite-health.json; then
    break
  fi
  sleep 2
done
cat /tmp/elite-health.json

webdist="$release/apps/mobile/dist-progress"
test -f "$webdist/index.html"
test -d "$webdist/_expo"
rm -rf /var/www/elite-task/_expo
cp -a "$webdist/_expo" /var/www/elite-task/_expo
if [[ -d "$webdist/assets" ]]; then
  rm -rf /var/www/elite-task/assets
  cp -a "$webdist/assets" /var/www/elite-task/assets
fi
install -o www-data -g www-data -m 0644 "$webdist/index.html" /var/www/elite-task/app.html
install -o www-data -g www-data -m 0644 "$webdist/favicon.ico" /var/www/elite-task/favicon.ico
install -o www-data -g www-data -m 0644 "$webdist/metadata.json" /var/www/elite-task/metadata.json
chown -R www-data:www-data /var/www/elite-task/_expo /var/www/elite-task/assets

systemctl is-active elite-task.service
runuser -u elite-task --preserve-environment -- \
  /bin/bash -c "cd '$release/apps/api' && /opt/elite-task/venv/bin/alembic current"
