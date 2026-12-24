#!/usr/bin/env bash
# Demonstrations on this laptop: scripts/run_demos.sh motion|pictures FOLDER [--per-skill N]. Continues where it stopped. See scripts/vla_record.py.
set -uo pipefail
cd "$(dirname "$0")/.."
step=$1 out=$2; shift 2
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:demos" || exit 1
workers=1; [ "$step" = motion ] && workers=${WORKERS:-4}
exec .venv/bin/python scripts/vla_record.py "$step" --out "$out" --sim gazebo --workers "$workers" "$@"
