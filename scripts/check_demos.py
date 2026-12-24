#!/usr/bin/env python3
"""Checks recorded demonstrations before money is spent on training with them. Reads every demo and opens some pictures. CPU only.

  .venv/bin/python scripts/check_demos.py results/demos        writes FOLDER/check.json, prints one line per finding. Exit code 0: no fault
FAULT = do not train with this. NOTE = look at it, then decide.
"""
import argparse
import gzip
import hashlib
import json
import math
import sys
import zipfile
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core.heldout_check import pt_seg, segs  # noqa: E402
from subvla_core.recorder import read_pictures  # noqa: E402
from subvla_core.vla_io import ACTION, STATE  # noqa: E402

N_STATE, N_ACTION = (x if isinstance(x, int) else len(x) for x in (STATE, ACTION))
WANT = {"follow_pipeline": 150, "find_leak": 150, "close_valve": 150}        # docs/plan.md: at least 450 of 600


def near_pipe(case, pos):
    """The sonar can see a pipe only from close by: under 2 m above it and 1 m beside it. While the robot comes down from far above, the picture is empty."""
    return any(pos[2] + p["depth_m"] < 2 and pt_seg(pos[:2], a, b) < 1 for p in case["pipelines"] for a, b in segs(p["points"]))


def one(folder):
    """Facts about one demo, or what is wrong with it."""
    out = {"name": folder.name, "skill": folder.name.rsplit("_", 1)[0], "faults": []}
    try:
        d = json.loads(gzip.decompress((folder / "demo.json.gz").read_bytes()))
        s, a = (np.array([f[k] for f in d["frames"]], float) for k in ("state", "action"))
        t = np.array([f["t"] for f in d["frames"]])
        if s.shape[1:] != (N_STATE,) or a.shape[1:] != (N_ACTION,):
            out["faults"].append("size of state or action")
        if not (np.isfinite(s).all() and np.isfinite(a).all()):
            out["faults"].append("a value is not a number")
        if len(t) < 15 or abs(np.diff(t) - 0.2).max() > 0.02:
            out["faults"].append("frames are not 0.2 s apart")
        if np.abs(a[:, :3]).max() > 0.55:
            out["faults"].append("commanded speed over 0.5 m/s")
        out |= {"frames": len(t), "text": d["text"], "vis": d["case"]["visibility_m"], "bumped": d["bumped"], "case": hashlib.sha256(json.dumps(d["case"], sort_keys=True).encode()).hexdigest()}
        out["sum"] = [a.sum(0).tolist(), (a ** 2).sum(0).tolist()]
        out["moves"] = float(np.linalg.norm(np.array(d["frames"][-1]["pos"]) - d["frames"][0]["pos"]))
        z = (folder / "pictures.zip").read_bytes()
        with zipfile.ZipFile(folder / "pictures.zip") as f:
            if f.testzip() or len(f.namelist()) < 3 * len(t):
                out["faults"].append("pictures missing or damaged")
        # Empty sonar pictures are normal before the robot has turned to the pipe and at the pipe's end, where it looks into open water.
        look, empty, near, near_empty = range(0, len(t), 8), 0, 0, 0
        for i in look:
            p = {k: np.asarray(v) for k, v in read_pictures(z, i).items()}
            dark, close = p["sonar"].max() == 0, near_pipe(d["case"], d["frames"][i]["pos"])
            empty, near, near_empty = empty + dark, near + close, near_empty + (dark and close)
            if len(p) != 3:
                out["faults"].append("not three pictures")
        out["empty"] = empty / len(look)
        out["near_empty"] = near_empty / max(near, 1)
        if not near:
            out["faults"].append("never close to a pipe")
        elif out["near_empty"] > 0.6:
            out["faults"].append(f"{out['near_empty']:.0%} of the sonar pictures are empty close to a pipe")
    except Exception as e:
        out["faults"].append(f"cannot be read ({type(e).__name__})")
    return out


def judge(rows, train, val, want):
    faults = [f"{r['name']}: {', '.join(sorted(set(r['faults'])))}" for r in rows if r["faults"]]
    notes, good = [], [r for r in rows if not r["faults"]]
    skills = Counter(r["skill"] for r in good)
    faults += [f"only {skills[k]} demos of {k}, wanted {n}" for k, n in want.items() if skills[k] < n]
    if set(train) & set(val):
        faults.append("a demo is in training and validation")
    if {r["name"] for r in rows} != set(train) | set(val):
        faults.append("the lists and the folders do not match")
    cases = Counter(r["case"] for r in good)
    if twice := sum(n - 1 for n in cases.values()):
        faults.append(f"{twice} demos show the same world twice")
    if not good:
        return faults or ["no demos"], notes, {}
    n = sum(r["frames"] for r in good)
    a = np.array([r["sum"] for r in good]).sum(0) / n
    spread = np.sqrt(np.maximum(a[1] - a[0] ** 2, 0))
    still = [i for i in range(N_ACTION) if spread[i] < 1e-4]
    if still:
        notes.append(f"action values that never change: {still}")
    if len({r["text"] for r in good}) < 6:
        notes.append("fewer than 6 different orders")
    vis = [r["vis"] for r in good]
    blind = sum(v < 1 for v in vis) / len(vis)
    if not 0.1 < blind < 0.7:
        notes.append(f"{blind:.0%} of the demos are nearly blind (under 1 m)")
    return faults, notes, {"demos": len(good), "by_skill": dict(skills), "frames": n, "hours": round(n / 5 / 3600, 2), "nearly_blind": round(blind, 2),
                           "visibility_m": [round(min(vis), 2), round(max(vis), 2)], "orders": len({r["text"] for r in good}), "sonar_empty": round(float(np.mean([r["empty"] for r in good])), 3), "sonar_empty_near_pipe": round(float(np.mean([r["near_empty"] for r in good])), 3), "bumped": round(sum(r["bumped"] for r in good) / len(good), 2),
                           "action_spread": [round(float(x), 3) for x in spread], "train": len(train), "val": len(val)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--want", type=int, help="demos per skill instead of 150 (samples)")
    a = p.parse_args()
    train, val = ((a.folder / f"{k}.txt").read_text().split() for k in ("train", "val"))
    with get_context("fork").Pool(4) as pool:
        rows = pool.map(one, [a.folder / "demos" / n for n in sorted({*train, *val})])
    faults, notes, facts = judge(rows, train, val, WANT if a.want is None else dict.fromkeys(WANT, a.want))
    sim = (a.folder / "simulator.txt").read_text().strip()
    if sim != "gazebo":
        notes.append(f"simulator: {sim}, not for training")
    tries = [json.loads(x) for x in (a.folder / "tries.jsonl").read_text().splitlines()] if (a.folder / "tries.jsonl").exists() else []
    facts |= {"tries": len(tries), "left_out": dict(Counter(str(t.get("why")) for t in tries if not t.get("ok"))), "ends": dict(Counter(str(t.get("ends")) for t in tries if t.get("ok")))}
    (a.folder / "check.json").write_text(json.dumps({"ok": not faults, "faults": faults, "notes": notes, "facts": facts}, indent=1))
    print(*(f"FAULT {f}" for f in faults), *(f"NOTE {n}" for n in notes), json.dumps(facts, indent=1), "OK" if not faults else f"{len(faults)} fault(s)", sep="\n")
    return int(bool(faults))


if __name__ == "__main__":
    sys.exit(main())
