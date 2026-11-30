#!/usr/bin/env bash
set -euo pipefail

curl -fsS https://task.manager-sl.ru/health
printf '\n'
curl -fsS -o /dev/null -w 'app:%{http_code} size:%{size_download}\n' \
  https://task.manager-sl.ru/app.html
bundle="$(grep -oE '/_expo/static/js/web/[^\"]+\.js' /var/www/elite-task/app.html | head -1)"
test -n "$bundle"
curl -fsS -o /dev/null -w 'bundle:%{http_code} size:%{size_download}\n' \
  "https://task.manager-sl.ru$bundle"
progress_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST \
  http://127.0.0.1:8000/tasks/1/progress/1)"
test "$progress_status" = "401"
echo 'progress-openapi:ok'
curl -fsS https://task.manager-sl.ru/admin-assets/app.js > /tmp/elite-admin.js
grep -q 'recent-tasks' /tmp/elite-admin.js
echo 'admin-recent-tasks:ok'
runuser -u postgres -- psql -d elite_task -Atc \
  "select count(*) from information_schema.tables where table_name = 'task_progress';"
systemctl is-active elite-task.service
journalctl -u elite-task.service -n 15 --no-pager
