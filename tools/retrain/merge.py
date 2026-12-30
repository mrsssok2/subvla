#!/usr/bin/env python3
"""merge.py OLD NEW OUT: one LeRobot dataset out of two. Keeps the OLD normalisation: the model that goes on learning was trained with it."""
import json
import shutil
import sys
from pathlib import Path


def main(old, new, out):
    from lerobot.datasets.aggregate import aggregate_datasets
    a, b = (json.loads((d / "meta/info.json").read_text()) for d in (old, new))
    if any(a["features"][k]["shape"] != b["features"][k]["shape"] or a["features"][k]["dtype"] != b["features"][k]["dtype"] for k in a["features"]) or a["fps"] != b["fps"]:
        raise SystemExit("the two datasets do not have the same form")
    aggregate_datasets(["subvla/old", "subvla/new"], "subvla/demos", roots=[old, new], aggr_root=out)
    c = json.loads((out / "meta/info.json").read_text())
    if c["total_frames"] != a["total_frames"] + b["total_frames"] or c["total_episodes"] != a["total_episodes"] + b["total_episodes"]:
        raise SystemExit("frames got lost")
    shutil.copy(old / "meta/stats.json", out / "meta/stats.json")
    print(json.dumps({"old": a["total_frames"], "new": b["total_frames"], "both": c["total_frames"], "share_new": round(b["total_frames"] / c["total_frames"], 2)}))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:4]))
