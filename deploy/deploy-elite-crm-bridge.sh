#!/usr/bin/env bash
set -euo pipefail

release=/opt/elite-task/releases/20261108T-crm-bridge
env_file=/etc/elite-task/elite-task.env
integration_key=$(tr -d '\r\n' < /tmp/elite-integration-key)
service_token=$(tr -d '\r\n' < /tmp/elite-service-token)

python3 - "$env_file" "$service_token" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
values = {
    'MANAGER_SL_API_URL': 'https://manager-sl.ru',
    'MANAGER_SL_SERVICE_TOKEN': sys.argv[2],
    'CRM_LEAD_PROJECT_NAME': '"Заявки с сайта"',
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
chmod 600 "$env_file"

set -a
source "$env_file"
set +a
cd "$release/apps/api"
/opt/elite-task/venv/bin/alembic upgrade head

INTEGRATION_KEY="$integration_key" /opt/elite-task/venv/bin/python - <<'PY'
import asyncio
import hashlib
import os
from sqlalchemy import select
from app.db import SessionLocal
from app.enums import UserRole
from app.models import IntegrationKey, User

async def main():
    raw = os.environ['INTEGRATION_KEY']
    digest = hashlib.sha256(raw.encode()).hexdigest()
    async with SessionLocal() as session:
        owner = await session.scalar(
            select(User).where(
                User.is_active.is_(True),
                User.role.in_((UserRole.LEADER, UserRole.ADMIN)),
            ).order_by(User.id)
        )
        if owner is None:
            raise RuntimeError('No active leader/admin for CRM integration key')
        record = await session.scalar(select(IntegrationKey).where(IntegrationKey.key_hash == digest))
        if record is None:
            session.add(IntegrationKey(
                owner_id=owner.id,
                name='ManagerSL website leads',
                key_prefix=raw[:16],
                key_hash=digest,
                is_active=True,
            ))
        else:
            record.is_active = True
        await session.commit()

asyncio.run(main())
PY

ln -sfn "$release" /opt/elite-task/current.next
mv -Tf /opt/elite-task/current.next /opt/elite-task/current
systemctl restart elite-task.service
systemctl is-active --quiet elite-task.service
rm -f /tmp/elite-integration-key /tmp/elite-service-token
