#!/usr/bin/env bash
set -euo pipefail

release="/opt/elite-task/releases/20261114T-account-delete"
webdist="$release/apps/mobile/dist-account-delete"
archive="/tmp/elite-task-web-account-delete-final.tar.gz"

test "$(readlink -f /opt/elite-task/current)" = "$release"
test -f "$archive"
rm -rf "$webdist"
mkdir -p "$webdist"
tar -xzf "$archive" -C "$webdist"
chown -R elite-task:elite-task "$webdist"

rm -rf /var/www/elite-task/_expo
cp -a "$webdist/_expo" /var/www/elite-task/_expo
rm -rf /var/www/elite-task/assets
cp -a "$webdist/assets" /var/www/elite-task/assets
install -o www-data -g www-data -m 0644 "$webdist/index.html" /var/www/elite-task/app.html
for file in favicon.ico metadata.json legal.css privacy.html terms.html support.html delete-account.html; do
  install -o www-data -g www-data -m 0644 "$webdist/$file" "/var/www/elite-task/$file"
done
chown -R www-data:www-data /var/www/elite-task/_expo /var/www/elite-task/assets

bundle="$(grep -oE '/_expo/static/js/web/[^\"]+\.js' /var/www/elite-task/app.html | head -1)"
test -n "$bundle"
curl -fsS -o /dev/null "https://task.manager-sl.ru$bundle"
echo "$bundle"
