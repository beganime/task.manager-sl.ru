#!/usr/bin/env bash
set -euo pipefail

test "$(readlink -f /tmp/pytest-of-codex-deploy)" = "/tmp/pytest-of-codex-deploy"
kill 204783 2>/dev/null || true
rm -rf /tmp/pytest-of-codex-deploy
df -h /tmp
rm -f /tmp/elite-account-test.out /tmp/elite-account-test.done
cd /tmp/elite-account-delete-verify/apps/api
nohup sh -c '/opt/elite-task/venv/bin/python -m pytest -q > /tmp/elite-account-test.out 2>&1; touch /tmp/elite-account-test.done' \
  </dev/null >/dev/null 2>&1 &
echo restarted
