#!/usr/bin/env bash
# One command for the exam night: takes the machine lock, starts or continues the exam, always leaves a summary.
#   scripts/run_exam.sh                              the VLA, all 3 runs, starts no new episode after 8 hours
#   scripts/run_exam.sh --controller baseline        the scripted baseline
#   scripts/run_exam.sh --controller hybrid          the VLA flies there, a script turns the valve
#   scripts/run_exam.sh --dev FOLDER                 rehearsal with development cases
# Continue after a stop or crash: the same command again. Results: results/exam2/<controller>/SUMMARY.md
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/gpu_lock.sh && gpu_lock_acquire "subvla:exam" || exit 1
.venv/bin/python scripts/exam.py run --hours "${HOURS:-8}" "$@"
