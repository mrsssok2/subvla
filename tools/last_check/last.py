#!/usr/bin/env python3
"""Last Gazebo check and demo film on one rented Vast box, laptop side. Renting, timer, upload, copying home and deleting are those of tools/hybrid/hybrid.py and compare.py.

  last.py pack | offers                          free
  last.py check --max-usd 0.60 [--machine N]     RENTS: the check, then the film flights, then deletes the box
  last.py resume | clean
"""
import json
import random
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/hybrid"), str(ROOT / "tools/vast_compare")]
import hybrid as Hy  # noqa: E402

C, V = Hy.C, Hy.V
C.APPROVED_USD = 0.60               # user, 2026-12-31: machine 136748 (46187 as backup), the check only, at most $0.60. After this check the project stops
C.LABEL = V.LABEL = "subvla-last"
C.OUT, C.UP = ROOT / "results/last_check", ROOT / "results/last_check/upload"
HYBRID_JOB, HYBRID_PACK = C.job, Hy.pack
W8 = ROOT / "results/step3/sealed/w8.json"


def job(what):
    text, a = HYBRID_JOB(what), "tools/hybrid/box_hybrid.py"
    if text.count(a) != 1:
        raise V.Stop("hybrid.py has changed: look at job()")
    return text.replace(a, "tools/last_check/box_last.py")


def drawn():
    """8 orders of batch w8, drawn by seed. Not in git, not printed."""
    return random.Random(5300).sample([o["text"] for o in json.loads(W8.read_text())], 8)


def pack():
    HYBRID_PACK()
    (C.UP / "orders.json").write_text(json.dumps(drawn()))
    with tarfile.open(C.UP / "suites.tar", "a") as t:
        t.add(C.UP / "orders.json", "suites/orders.json")
    m = json.loads((C.UP / "MANIFEST.json").read_text())
    m["files"]["suites.tar"] = C.sha(C.UP / "suites.tar")
    (C.UP / "MANIFEST.json").write_text(json.dumps(m, indent=1))


C.job, Hy.pack, main = job, pack, Hy.main

if __name__ == "__main__":
    sys.exit(main())
