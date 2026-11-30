#!/usr/bin/env bash
set -uo pipefail

release=/opt/elite-task/releases/20261108T-landing
sudo mkdir -p "$release"
sudo tar -xzf /tmp/elite-task-landing-20261108.tar.gz -C "$release"
sudo chown -R codex-deploy:codex-deploy "$release"
cd "$release/apps/api"
/opt/elite-task/venv/bin/pytest -q > /tmp/elite-landing-tests.log 2>&1
code=$?
tail -100 /tmp/elite-landing-tests.log
exit "$code"
