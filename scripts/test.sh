#!/usr/bin/env bash
# All offline tests, one low-priority process per test file, 4 at a time. Exit code 1 if anything fails.
cd "$(dirname "$0")/.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
ls tests/test_*.py | xargs -P 4 -I{} sh -c 'out=$(nice -n 19 .venv/bin/python -m pytest -q --tb=short -p no:cacheprovider {} 2>&1); c=$?; echo "== {}: $(echo "$out" | tail -1)"; [ $c = 0 ] || { echo "$out" | tail -40; exit 1; }'
