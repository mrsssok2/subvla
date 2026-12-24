#!/usr/bin/env bash
# A whole night with one command: scripts/run_night.sh night1. Holds the machine lock all the time. See scripts/chain.py and docs/runbook.md.
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:${1:-night}" || exit 1
exec nice -n 5 .venv/bin/python scripts/chain.py "$@"
