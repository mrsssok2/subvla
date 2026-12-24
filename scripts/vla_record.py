#!/usr/bin/env python3
"""Records the demonstrations. Two steps, both continue where they stopped and always leave OUT/SUMMARY.md and summary.json.

  vla_record.py motion   --out DIR --sim local --workers 10     fly the teacher, no pictures (rented box that is the ROS image)
  vla_record.py pictures --out DIR --sim gazebo                 put Gazebo back to every recorded moment and take the pictures (laptop, needs the lock)
  --sim toy: dry run without Gazebo. --per-skill N, --hours H. Settings: config/vla.yaml
"""
import argparse
import gzip
import hashlib
import json
import os
import shutil
import statistics
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core import demo_cases  # noqa: E402
from subvla_core.danger import Checker  # noqa: E402
from subvla_core.gazebo_backend import GazeboBackend, LocalBackend  # noqa: E402
from subvla_core.grading import grade_world  # noqa: E402
from subvla_core.recorder import why_not  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402

MORE = 1.6                      # at most this many tries per wanted demo


def save(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def is_val(name, share):
    return int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < share


class Run:
    def __init__(self, out, sim, cfg):
        self.out, self.cfg, self.lock, self.t0 = out, cfg, threading.Lock(), time.monotonic()
        self.sim, self.times, self.errors = sim, [], Counter()
        self.backend = GazeboBackend(raw=None) if sim == "gazebo" else LocalBackend("toy" if sim == "toy" else "gazebo", raw=out / "logs")
        self.grading = {**yaml.safe_load((ROOT / "config/exam.yaml").read_text())["problem_known"], "torque_max_nm": 0.6}
        self.boxes = Checker().boxes
        self.log = out / "tries.jsonl"
        self.tries = {}
        for line in self.log.read_text().splitlines() if self.log.exists() else []:
            try:
                r = json.loads(line)
                self.tries[r["name"]] = r
            except ValueError:              # half a line after a crash: that demo is done again
                pass

    def motion(self, skill, seed):
        name, t0 = f"{skill}_{seed:04d}", time.monotonic()
        case = demo_cases.case(skill, seed, self.cfg["wrong_map"])
        rec = self.backend.run({"key": name, "controller": "demo", "suite": "mission_v1", "arm": "both", "seed": seed, "record": self.cfg}, case, None)
        demo = rec.pop("demo")
        why = why_not(demo, grade_world("mission_v1", case, rec, self.grading, self.boxes))
        if why is None:
            (self.out / "demos" / name).mkdir(parents=True, exist_ok=True)
            save(self.out / "demos" / name / "demo.json.gz", gzip.compress(json.dumps(demo).encode(), 6))
        r = {"name": name, "skill": skill, "ok": why is None, "why": why, "frames": len(demo["frames"]), "ends": case["expect"], "sim": self.backend.name,
             "wall_s": round(time.monotonic() - t0, 1)}
        with self.lock:
            self.tries[name] = r
            with open(self.log, "a") as f:
                f.write(json.dumps(r) + "\n")

    def pictures(self, folder):
        demo = json.loads(gzip.decompress((folder / "demo.json.gz").read_bytes()))
        rec = self.backend.run({"key": folder.name, "controller": "replay", "suite": "mission_v1", "arm": "both", "seed": demo["seed"]}, demo, None)
        save(folder / "pictures.zip", rec["zip"])

    def guarded(self, what, *a):
        t0 = time.monotonic()
        try:
            what(*a)
            self.times.append(time.monotonic() - t0)
        except Exception as e:              # one bad episode must not end the night
            with self.lock:
                self.errors[type(e).__name__] += 1


def have(run, skill):
    return sum(r["ok"] for r in run.tries.values() if r["skill"] == skill)


def summary(run, a, stopped):
    folders = sorted(p for p in (run.out / "demos").glob("*") if (p / "demo.json.gz").exists())
    ready = [p for p in folders if (p / "pictures.zip").exists()]
    names = {k: [p.name for p in ready if is_val(p.name, run.cfg["val"]) == (k == "val")] for k in ("train", "val")}
    for k, v in names.items():
        save(run.out / f"{k}.txt", "".join(f"{n}\n" for n in v).encode())
    size = sum(f.stat().st_size for p in folders for f in p.iterdir()) / 1e9
    got = {s: have(run, s) for s in demo_cases.SKILLS}
    if a.step == "motion":
        ok = all(n >= 0.75 * a.per_skill for n in got.values())
    else:
        ok = bool(folders) and len(ready) == len(folders)
    s = {"step": a.step, "ok": ok, "stopped": stopped, "sim": run.backend.name, "wanted_per_skill": a.per_skill, "usable": got, "tries": len(run.tries),
         "left_out": dict(Counter(r["why"] for r in run.tries.values() if not r["ok"])), "asks": sum(r["ok"] and r["ends"] == "ask" for r in run.tries.values()),
         "frames": sum(r["frames"] for r in run.tries.values() if r["ok"]), "with_pictures": len(ready), "train": len(names["train"]), "val": len(names["val"]),
         "gb": round(size, 2), "workers": a.workers, "sim_errors": dict(run.errors), "seconds_per_item": round(statistics.median(run.times), 1) if run.times else None,
         "wall_h": round((time.monotonic() - run.t0) / 3600, 2)}
    save(run.out / "summary.json", json.dumps(s, indent=1).encode())
    lines = [f"# Demonstrations: {a.step}", f"{time.strftime('%Y-%m-%d %H:%M')}, simulator: **{run.backend.name}**" + ("" if run.backend.real else " (DRY RUN, not usable for training)"),
             "", f"- Result: **{'OK' if ok else 'NOT COMPLETE'}**" + (f" (stopped: {stopped})" if stopped else ""),
             f"- Usable demos: {', '.join(f'{k} {v}' for k, v in got.items())} (wanted {a.per_skill} each, accepted from {0.75 * a.per_skill:.0f}). Tries: {len(run.tries)}",
             f"- Left out: {s['left_out'] or 'none'}. Demos that end with a question: {s['asks']}. Simulation errors: {s['sim_errors'] or 'none'}",
             f"- Frames: {s['frames']} at 5 Hz. With pictures: {len(ready)} of {len(folders)} demos ({s['train']} train, {s['val']} val). Size {s['gb']} GB",
             f"- Median {s['seconds_per_item']} s per item with {a.workers} at once; this start took {s['wall_h']} h", "",
             "Next: " + ("the same command again (it continues)" if not ok else "`vla_record.py pictures`" if a.step == "motion" else "`vla_box.py pack`")]
    save(run.out / "SUMMARY.md", ("\n".join(lines) + "\n").encode())
    return ok


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["motion", "pictures"])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--sim", choices=["gazebo", "local", "toy"], required=True)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--per-skill", type=int, default=load_config()["record"]["per_skill"])
    p.add_argument("--hours", type=float)
    a = p.parse_args()
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if a.sim == "gazebo" and not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        sys.exit("the machine lock is not held: scripts/gpu_lock.sh run subvla:record -- ...")
    (a.out / "demos").mkdir(parents=True, exist_ok=True)
    kind = a.out / "simulator.txt"          # toy and real demos must never end up in one folder
    if kind.exists() and kind.read_text() != ("toy" if a.sim == "toy" else "gazebo"):
        sys.exit("this folder was recorded with another simulator")
    kind.write_text("toy" if a.sim == "toy" else "gazebo")
    if shutil.disk_usage(a.out).free < (0.5e9 if a.sim == "toy" else 10e9):
        sys.exit("not enough disk space")
    run, stopped = Run(a.out, a.sim, load_config()["record"]), None
    late = lambda: a.hours is not None and time.monotonic() - run.t0 > a.hours * 3600
    try:
        if a.step == "pictures":
            jobs = [(run.pictures, p) for p in sorted((a.out / "demos").iterdir()) if (p / "demo.json.gz").exists() and not (p / "pictures.zip").exists()]
        else:
            seeds = range(int(MORE * a.per_skill) + 1)
            jobs = [(run.motion, k, s) for s in seeds for k in demo_cases.SKILLS if f"{k}_{s:04d}" not in run.tries]

        def one(job):
            if late() or a.step == "motion" and have(run, job[1]) >= a.per_skill:
                return
            run.guarded(*job)
        with ThreadPoolExecutor(a.workers) as pool:
            for i, _ in enumerate(pool.map(one, jobs), 1):
                if i % 20 == 0:
                    print(f"{i}/{len(jobs)} errors {dict(run.errors)}", flush=True)
                    summary(run, a, "still running")
        stopped = "time limit" if late() else None
    except KeyboardInterrupt:
        stopped = "stopped by the user"
    except Exception as e:
        stopped = type(e).__name__
        raise
    finally:
        ok = summary(run, a, stopped)
        run.backend.close()
    print((a.out / "SUMMARY.md").read_text())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
