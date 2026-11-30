#!/usr/bin/env bash
set -uo pipefail

cd /opt/elite-task/releases/20261108T-crm-bridge/apps/api
/opt/elite-task/venv/bin/pytest tests/test_crm_bridge.py tests/test_integrations.py -q \
  > /tmp/elite-focused-tests.log 2>&1
code=$?
tail -80 /tmp/elite-focused-tests.log
exit "$code"
