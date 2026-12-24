#!/usr/bin/env bash
# Unity pictures with one command: takes the machine lock, runs or continues, always leaves SUMMARY.md. See scripts/unity_render.py.
set -uo pipefail
cd "$(dirname "$0")/.."
case " $* " in *" --sim fake "*) exec .venv/bin/python scripts/unity_render.py "$@";; esac      # dry run: no lock needed
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:unity" || exit 1
exec .venv/bin/python scripts/unity_render.py "$@"
