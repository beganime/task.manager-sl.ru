#!/usr/bin/env bash
set -uo pipefail

cd /opt/elite-task/releases/20261108T-crm-bridge/apps/api
/opt/elite-task/venv/bin/pytest -q > /tmp/elite-full-tests.log 2>&1
code=$?
tail -100 /tmp/elite-full-tests.log
exit "$code"
