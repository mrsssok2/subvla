#!/usr/bin/env python3
"""Gazebo check of the arm rules on one rented Vast box, laptop side (docs/exam2/gazebo_check.md). Everything about renting is that of tools/hybrid/hybrid.py and compare.py.

  rules.py pack | offers                          free
  rules.py check --max-usd 0.60 [--machine N]     RENTS: 80 flights, then deletes the box
  rules.py resume | clean
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/hybrid"), str(ROOT / "tools/vast_compare")]
import hybrid as Hy  # noqa: E402

C, V = Hy.C, Hy.V
C.APPROVED_USD = 0.89               # both checks together: the first one is noted with $0.28 (done), the repeat may cost at most $0.60 (user, 2026-12-31: machine 160124 or 59068). None: nothing can be rented
C.LABEL = V.LABEL = "subvla-rules"
C.OUT, C.UP = ROOT / "results/rules_check", ROOT / "results/rules_check/upload"
HYBRID_JOB = C.job


def job(what):
    text, a = HYBRID_JOB(what), "tools/hybrid/box_hybrid.py"
    if text.count(a) != 1:
        raise V.Stop("hybrid.py has changed: look at job()")
    return text.replace(a, "tools/rules_check/box_rules.py")


C.job = job
main = Hy.main

if __name__ == "__main__":
    sys.exit(main())
