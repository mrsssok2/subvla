#!/usr/bin/env bash
# Rehearsal of the exam with development cases: scripts/run_dev.sh vla|baseline. Continues; leaves results/dev/<controller>/DEV_SUMMARY.md.
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:dev" || exit 1
exec .venv/bin/python scripts/dev_run.py "$@"
