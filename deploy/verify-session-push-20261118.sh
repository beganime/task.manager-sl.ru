#!/usr/bin/env bash
set -euo pipefail

curl -fsS https://task.manager-sl.ru/health
printf '\n'
refresh_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST \
  -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8000/auth/refresh)"
test "$refresh_status" = "422"
session_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST \
  http://127.0.0.1:8000/auth/session)"
test "$session_status" = "401"
echo 'session-refresh-routes:ok'
bundle="$(grep -oE '/_expo/static/js/web/[^\"]+\.js' /var/www/elite-task/app.html | head -1)"
test -n "$bundle"
curl -fsS -o /dev/null -w 'bundle:%{http_code} size:%{size_download}\n' \
  "https://task.manager-sl.ru$bundle"
echo "$bundle"
runuser -u postgres -- psql -d elite_task -Atc \
  "select 'active_users=' || count(*) from users where is_active = true; select 'push_users=' || count(distinct user_id) from push_tokens;"
systemctl is-active elite-task.service
test "$(readlink -f /opt/elite-task/current)" = "/opt/elite-task/releases/20261118T-session-push"
