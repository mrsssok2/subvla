#!/usr/bin/env python3
"""Demos (demo.json.gz + pictures.zip) to a LeRobot 0.4.2 dataset. Runs where LeRobot is installed.

  vla_to_lerobot.py --demos DIR --list train.txt --out DIR [--limit N] [--images] [--unity unity.txt]
  --images: no video files. --unity: list of the demos whose camera pictures come from Unity (pictures_unity.zip)
Adapted from gurdy4 scripts/vla_to_lerobot.py (docs/provenance.md).
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core.recorder import read_pictures  # noqa: E402
from subvla_core.vla_io import ACTION, IMAGES, SHAPES, STATE  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402

MIN_STD = 0.02          # a column that hardly changes would be blown up by the normalisation (value / spread)


def features(videos):
    f = {IMAGES[n]: {"dtype": "video" if videos else "image", "shape": s, "names": ["height", "width", "channels"]} for n, s in SHAPES.items()}
    return f | {"observation.state": {"dtype": "float32", "shape": (len(STATE),), "names": STATE}, "action": {"dtype": "float32", "shape": (len(ACTION),), "names": ACTION}}


def fix_stats(path):
    """Checks the normalisation values and lifts tiny spreads. Returns the lifted columns."""
    stats, lifted = json.loads(path.read_text()), []
    for key, names in (("observation.state", STATE), ("action", ACTION)):
        mean, std = np.array(stats[key]["mean"], float), np.array(stats[key]["std"], float)
        if mean.shape != (len(names),) or not np.isfinite([mean, std]).all():
            raise SystemExit(f"normalisation of {key} is not usable")
        lifted += [names[i] for i in np.flatnonzero(std < MIN_STD)]
        stats[key]["std"] = np.maximum(std, MIN_STD).tolist()
    path.write_text(json.dumps(stats, indent=4))
    return lifted


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--demos", type=Path, required=True)
    p.add_argument("--list", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--images", action="store_true")
    p.add_argument("--unity", type=Path)
    a = p.parse_args()
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    names = a.list.read_text().split()[: a.limit or None]
    ds = LeRobotDataset.create(repo_id="subvla/demos", fps=load_config()["fps"], features=features(not a.images), root=a.out, robot_type="subvla_rov", use_videos=not a.images)
    total, unity = 0, set(a.unity.read_text().split()) if a.unity else set()
    for i, name in enumerate(names):
        demo = json.loads(gzip.decompress((a.demos / name / "demo.json.gz").read_bytes()))
        zipped = (a.demos / name / "pictures.zip").read_bytes()
        looks = (a.demos / name / "pictures_unity.zip").read_bytes() if name in unity else None
        for k, f in enumerate(demo["frames"]):
            state, action = np.array(f["state"], np.float32), np.array(f["action"], np.float32)
            if state.shape != (len(STATE),) or action.shape != (len(ACTION),) or not np.isfinite(state).all() or not np.isfinite(action).all():
                raise SystemExit(f"{name} frame {k}: unusable values")
            ds.add_frame({**{IMAGES[n]: img for n, img in read_pictures(zipped, k, looks).items()}, "observation.state": state, "action": action, "task": demo["text"]})
            total += 1
        ds.save_episode()
        if i % 25 == 0:
            print(f"{i + 1}/{len(names)} demos, {total} frames", flush=True)
    ds.finalize()
    print(json.dumps({"demos": len(names), "frames": total, "unity": len(unity & set(names)), "lifted": fix_stats(a.out / "meta/stats.json")}))


if __name__ == "__main__":
    main()
