#!/usr/bin/env bash
set -euo pipefail

cd /opt/sl-system/manager

secret_dir=/etc/sl-system/elite-task-bridge
sudo install -d -m 700 "$secret_dir"

if [[ ! -s "$secret_dir/integration_key" ]]; then
  printf 'et_live_%s\n' "$(openssl rand -hex 32)" | sudo tee "$secret_dir/integration_key" >/dev/null
fi
if [[ ! -s "$secret_dir/service_token" ]]; then
  openssl rand -hex 48 | sudo tee "$secret_dir/service_token" >/dev/null
  printf '\n' | sudo tee -a "$secret_dir/service_token" >/dev/null
fi
sudo chmod 600 "$secret_dir/integration_key" "$secret_dir/service_token"

integration_key=$(sudo tr -d '\r\n' < "$secret_dir/integration_key")
service_token=$(sudo tr -d '\r\n' < "$secret_dir/service_token")

sudo python3 - "$integration_key" "$service_token" <<'PY'
from pathlib import Path
import sys

path = Path('/opt/sl-system/manager/.env')
values = {
    'ELITE_TASK_API_URL': 'https://task.manager-sl.ru',
    'ELITE_TASK_INTEGRATION_KEY': sys.argv[1],
    'ELITE_TASK_SERVICE_TOKEN': sys.argv[2],
}
lines = path.read_text().splitlines()
seen = set()
result = []
for line in lines:
    key = line.split('=', 1)[0] if '=' in line else ''
    if key in values:
        result.append(f'{key}={values[key]}')
        seen.add(key)
    else:
        result.append(line)
for key, value in values.items():
    if key not in seen:
        result.append(f'{key}={value}')
path.write_text('\n'.join(result) + '\n')
PY

sudo docker compose build web celery celery-beat
sudo docker compose run --rm web python manage.py migrate
sudo docker compose up -d web celery celery-beat
sudo docker compose ps web celery celery-beat
sudo docker compose exec -T web python manage.py check
