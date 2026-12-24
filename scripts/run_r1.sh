#!/usr/bin/env bash
# Run R1 with one command: waits for the machine lock, runs or continues, always leaves results/r1/SUMMARY.md. See scripts/r1.py.
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:r1" || exit 1
exec .venv/bin/python scripts/r1.py "$@"
