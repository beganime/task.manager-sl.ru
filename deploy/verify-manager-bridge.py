import os
from datetime import datetime, timezone

import requests

response = requests.post(
    os.environ["ELITE_TASK_API_URL"].rstrip("/") + "/integrations/v1/crm/leads",
    headers={"X-API-Key": os.environ["ELITE_TASK_INTEGRATION_KEY"]},
    json={
        "external_id": "integration-check-20261108",
        "full_name": "Проверка интеграции",
        "direction": "Системная проверка",
        "crm_url": "https://manager-sl.ru/",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    },
    timeout=20,
)
response.raise_for_status()
data = response.json()
assert data["status"] == "new", data
print({"status_code": response.status_code, "notified": data["notified"], "status": data["status"]})
