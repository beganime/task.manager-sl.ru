#!/usr/bin/env bash
set -euo pipefail

release="/opt/elite-task/releases/20261114T-account-delete"
backup="/var/backups/elite-task/20261114T-account-delete"
archive="/tmp/elite-task-release-20261114-account-delete.tar.gz"

test -f "$archive"
mkdir -p "$release" "$backup"
cp -a /opt/elite-task/current/. "$release/"
tar -xzf "$archive" -C "$release"
chown -R elite-task:elite-task "$release"

cp -a /var/www/elite-task "$backup/web"
runuser -u postgres -- pg_dump elite_task | gzip > "$backup/elite_task.sql.gz"

ln -sfn "$release" /opt/elite-task/current
systemctl restart elite-task.service
for _ in 1 2 3 4 5 6; do
  if curl -fsS http://127.0.0.1:8000/health > /tmp/elite-health.json; then
    break
  fi
  sleep 2
done
cat /tmp/elite-health.json

webdist="$release/apps/mobile/dist-account-delete"
test -f "$webdist/index.html"
test -f "$webdist/delete-account.html"
test -d "$webdist/_expo"
rm -rf /var/www/elite-task/_expo
cp -a "$webdist/_expo" /var/www/elite-task/_expo
if [[ -d "$webdist/assets" ]]; then
  rm -rf /var/www/elite-task/assets
  cp -a "$webdist/assets" /var/www/elite-task/assets
fi
install -o www-data -g www-data -m 0644 "$webdist/index.html" /var/www/elite-task/app.html
for file in favicon.ico metadata.json legal.css privacy.html terms.html support.html delete-account.html; do
  install -o www-data -g www-data -m 0644 "$webdist/$file" "/var/www/elite-task/$file"
done
chown -R www-data:www-data /var/www/elite-task/_expo /var/www/elite-task/assets

systemctl is-active elite-task.service
test "$(readlink -f /opt/elite-task/current)" = "$release"
