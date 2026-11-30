#!/usr/bin/env bash
set -euo pipefail
sudo -u postgres psql -d elite_task -v ON_ERROR_STOP=1 <<'SQL'
DELETE FROM tester_applications WHERE email = 'integration-check@manager-sl.ru';
SQL
sudo -u postgres psql -d elite_task -At <<'SQL'
SELECT count(*)
FROM telegram_subscriptions ts
JOIN users u ON u.id = ts.user_id
WHERE u.is_active = true AND u.role IN ('leader', 'admin');
SQL
