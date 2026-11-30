#!/usr/bin/env bash
set -euo pipefail
sudo -u postgres psql -d elite_task -v ON_ERROR_STOP=1 <<'SQL'
DELETE FROM external_leads
WHERE source = 'manager_sl'
  AND external_id = 'integration-check-20261108';
SQL
