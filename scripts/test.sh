#!/usr/bin/env bash
# All offline tests, low priority, 6 processes at a time (JOBS=2: when another project uses the machine). Exit code 1 if anything fails.
# Files that fly the simulated robot (SLOW) are split into one process per test, the others run as whole files.
cd "$(dirname "$0")/.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
SLOW="tests/test_baseline.py tests/test_pilot.py tests/test_nodes.py tests/test_vla.py tests/test_vla_valve.py tests/test_vla_hybrid.py tests/test_takeover.py tests/test_unity.py"
ids=$(.venv/bin/python -m pytest --collect-only -q -p no:cacheprovider $SLOW 2>&1) || { echo "$ids" | tail -30; exit 1; }
{ echo "$ids" | grep '::'; for f in tests/test_*.py; do case " $SLOW " in *" $f "*) ;; *) echo "$f";; esac; done; } |
  xargs -d '\n' -P "${JOBS:-6}" -I{} sh -c 's=$(date +%s); out=$(nice -n 19 .venv/bin/python -m pytest -q --tb=short -p no:cacheprovider "$1" 2>&1); c=$?
    echo "== $1: $(echo "$out" | tail -1) [$(($(date +%s) - s)) s]"; [ $c = 0 ] || { echo "$out" | tail -40; exit 1; }' _ {}
