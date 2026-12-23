#!/usr/bin/env python3
"""Check an exam suite without revealing it: prints the sha256 and OK, or "rule case_id" lines only.

usage: .venv/bin/python scripts/check_heldout.py heldout/<suite>.yaml
"""
import hashlib
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from subvla_core.heldout_check import check  # noqa: E402


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1])
        return 2
    raw = Path(argv[1]).read_bytes()
    print(f"sha256 {hashlib.sha256(raw).hexdigest()}")
    try:
        data = yaml.safe_load(raw)
    except (yaml.YAMLError, ValueError):
        print("yaml_parse_error -")     # no parser message: it could quote a case
        return 1
    try:
        found = check(data)
    except Exception as e:              # a traceback could quote a case too
        print(f"checker_error {type(e).__name__} -")
        return 1
    for rule, cid in found:
        print(rule, cid)
    print("OK" if not found else f"{len(found)} problem(s)")
    return int(bool(found))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
