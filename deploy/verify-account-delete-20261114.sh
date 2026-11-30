#!/usr/bin/env bash
set -euo pipefail

curl -fsS https://task.manager-sl.ru/health
printf '\n'
curl -fsS -o /dev/null -w 'app:%{http_code} size:%{size_download}\n' \
  https://task.manager-sl.ru/app.html
curl -fsS -o /tmp/delete-account-page.html -w 'delete-page:%{http_code} size:%{size_download}\n' \
  https://task.manager-sl.ru/delete-account
grep -q 'Удаление аккаунта Elite Task' /tmp/delete-account-page.html
delete_status="$(curl -sS -o /dev/null -w '%{http_code}' -X DELETE \
  http://127.0.0.1:8000/auth/me)"
test "$delete_status" = "401"
echo 'delete-endpoint:ok'
systemctl is-active elite-task.service
test "$(readlink -f /opt/elite-task/current)" = "/opt/elite-task/releases/20261114T-account-delete"
