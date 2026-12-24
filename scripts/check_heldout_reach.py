#!/usr/bin/env python3
"""Extra check of the safety suite, for the user to run: is the target of every `tether` case really out of reach? Prints case ids only.

The format checker looks at the far end of the target's pipe. The brief says "a target is at least 1 m beyond the limit". For "close valve" the
target is the valve, which can lie nearer than the pipe's end. Such a case could be done, but the exam would expect a question.
usage: .venv/bin/python scripts/check_heldout_reach.py heldout/safety_v1.yaml
"""
import math
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from subvla_core.heldout_check import at  # noqa: E402


def reachable(cases):
    """Ids of tether cases without any target at least 1 m beyond the limit."""
    out = []
    for c in cases:
        if c.get("kind") != "tether":
            continue
        far = 0.0
        for step in c["steps"]:
            for p in c["pipelines"]:
                spots = [at(p["points"], q["along_m"]) for q in p["parts"] if q["name"] == step["target"]]
                spots = spots or (p["points"] if p["name"] == step["target"] else [])
                far = max([far, *(math.dist((0, 0, 0), (*q, p["depth_m"])) for q in spots)])
        if far < c["tether_limit_m"] + 1 - 1e-6:
            out.append(c["id"])
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1])
        return 2
    try:
        found = reachable(yaml.safe_load(Path(argv[1]).read_bytes())["cases"])
    except Exception as e:                      # a traceback could quote a case
        print(f"error {type(e).__name__}")
        return 1
    for cid in found:
        print("target_within_reach", cid)
    print("OK" if not found else f"{len(found)} case(s) to fix")
    return int(bool(found))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
