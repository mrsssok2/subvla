#!/usr/bin/env bash
# Run R2 with one command: teacher and baseline on 30 development missions. Continues; leaves results/r2/SUMMARY.md. See scripts/r2.py.
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:r2" || exit 1
exec .venv/bin/python scripts/r2.py "$@"
