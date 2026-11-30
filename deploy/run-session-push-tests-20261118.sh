#!/usr/bin/env bash
set -euo pipefail

verify_dir="/tmp/elite-session-push-verify"
archive="/tmp/elite-task-release-20261118-session-push.tar.gz"
test -f "$archive"
if [[ -e "$verify_dir" ]]; then
  test "$(readlink -f "$verify_dir")" = "$verify_dir"
  rm -rf "$verify_dir"
fi
mkdir -p "$verify_dir"
tar -xzf "$archive" -C "$verify_dir"
chown -R codex-deploy:codex-deploy "$verify_dir"
rm -f /tmp/elite-session-push-test.out /tmp/elite-session-push-test.done
cd "$verify_dir/apps/api"
runuser -u codex-deploy -- /opt/elite-task/venv/bin/python -m pytest -q \
  > /tmp/elite-session-push-test.out 2>&1
touch /tmp/elite-session-push-test.done
tail -25 /tmp/elite-session-push-test.out
