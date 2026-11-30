#!/usr/bin/env bash
set -euo pipefail

release=/opt/elite-task/releases/20261108T-landing
web_root=/var/www/elite-task
backup=/opt/elite-task/backups/20261108-landing

install -d -m 700 "$backup"
tar -czf "$backup/web-before.tar.gz" -C "$web_root" .
sudo -u postgres pg_dump elite_task > "$backup/database-before.sql"

set -a
source /etc/elite-task/elite-task.env
set +a
cd "$release/apps/api"
/opt/elite-task/venv/bin/alembic upgrade head

ln -sfn "$release" /opt/elite-task/current.next
mv -Tf /opt/elite-task/current.next /opt/elite-task/current
systemctl restart elite-task.service
systemctl is-active --quiet elite-task.service

mobile="$release/apps/mobile/dist-web-landing-release"
cp "$mobile/index.html" "$web_root/app.html"
cp "$mobile/favicon.ico" "$mobile/metadata.json" "$web_root/"
rm -rf "$web_root/_expo"
cp -a "$mobile/_expo" "$web_root/_expo"
cp -a "$mobile/assets/." "$web_root/assets/"
install -d -m 755 "$web_root/landing-assets"
cp "$release/apps/landing/index.html" "$web_root/index.html"
cp "$release/apps/landing/styles.css" "$release/apps/landing/app.js" "$web_root/landing-assets/"
cp "$release/apps/landing/assets/"* "$web_root/landing-assets/"
chown -R www-data:www-data "$web_root"
find "$web_root" -type d -exec chmod 755 {} +
find "$web_root" -type f -exec chmod 644 {} +

nginx_link=$(grep -rlF 'location ~ ^/(auth|admin|' /etc/nginx/sites-enabled /etc/nginx/conf.d | head -1 || true)
if [[ -z "$nginx_link" ]]; then
  echo "Elite Task nginx server block not found" >&2
  exit 1
fi
nginx_conf=$(readlink -f "$nginx_link")
case "$nginx_conf" in /etc/nginx/*) ;; *) echo "Unexpected nginx path" >&2; exit 1;; esac
if ! grep -qF '(auth|admin|public|' "$nginx_conf"; then
  sed -i 's/(auth|admin|users|/(auth|admin|public|users|/' "$nginx_conf"
fi
nginx -t
systemctl reload nginx
