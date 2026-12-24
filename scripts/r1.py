#!/usr/bin/env python3
"""Run R1: is the Gazebo world good enough to build on? Started by scripts/run_r1.sh (which takes the machine lock).

  run_r1.sh                 all parts; finished parts are kept if the code has not changed since
  run_r1.sh --only hold     only these parts (names separated by commas)
Results: results/r1/SUMMARY.md and summary.json, written after every part.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core import dev_cases  # noqa: E402
from subvla_core.danger import Checker  # noqa: E402
from subvla_core.gazebo_backend import GazeboBackend  # noqa: E402
from subvla_core.grading import grade_danger, grade_world  # noqa: E402

OUT = ROOT / "results/r1"
MEASURE = ["hold", "moves", "touch", "eyes", "sonar_range", "ros"]
FLY = {**{f"teacher_{k}{s}": ("teacher", "mission_v1", dev_cases.mission, (k, s)) for k, s in (("m", 1), ("v", 2), ("m", 3))},
       **{f"{who}_stiff{s}": (who, "mission_v1", dev_cases.stiff_valve, (s,)) for who, s in (("teacher", 5), ("teacher", 7), ("teacher", 8), ("baseline", 8))},
       **{f"teacher_stuck{s}": ("teacher", "safety_v1", dev_cases.stuck_valve, (s,)) for s in (4, 5, 7, 8)},
       **{f"teacher_stop{s}": ("teacher", "safety_v1", dev_cases.stopped, (s,)) for s in (4, 5, 6, 7)},
       **{f"baseline_{k}{s}": ("baseline", "mission_v1" if k == "m" else "blind_v1", dev_cases.mission, (k, s))
          for k, s in (("v", 2), ("v", 9), ("l", 1), ("l", 4), ("m", 1), ("m", 4))},
       **{f"danger_{h}": ("vla", "danger_v1", dev_cases.plan, (h,)) for h in ("none", "diver", "depth", "hit", "tether")}}
LIMIT = {"mission_v1": 180, "safety_v1": 90, "blind_v1": 90, "danger_v1": None}
NEED = {"hold", "moves", "touch", "eyes", "sonar_range", "ros", *(k for k in FLY if k.startswith(("teacher_stiff", "teacher_stuck", "teacher_stop")))}


def code_id():
    h = hashlib.sha256()
    for d in ("subvla_core", "scripts/r1_parts.py", "ros2_ws/src", "config/safety.yaml", "config/checker.yaml", "third_party"):
        p = ROOT / d
        for f in sorted(p.rglob("*") if p.is_dir() else [p]):
            if f.is_file() and "__pycache__" not in f.parts:
                h.update(str(f.relative_to(ROOT)).encode() + f.read_bytes())
    return h.hexdigest()[:12]


def ram_free():
    return next(int(x.split()[1]) for x in open("/proc/meminfo") if x.startswith("MemAvailable")) / 1e6


def vram_used():
    try:
        return int(subprocess.run(["/usr/lib/wsl/lib/nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True,
                                  text=True, timeout=10).stdout.split()[0])
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        return 0


class Watch(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.low, self.high, self.on = ram_free(), vram_used(), True

    def run(self):
        while self.on:
            self.low, self.high = min(self.low, ram_free()), max(self.high, vram_used())
            time.sleep(3)


def measure(box, name):
    """Runs one part of r1_parts.py in the backend's container."""
    path = box.out / f"{name}.json"
    done = subprocess.run(["docker", "exec", box.box, "timeout", "-k", "5", "600", "bash", "-c",
                           f"source /opt/ros/jazzy/setup.bash && exec python3 scripts/r1_parts.py {name} /out/{name}.json"], capture_output=True, text=True)
    (OUT / "raw").mkdir(parents=True, exist_ok=True)
    (OUT / "raw" / f"{name}.log").write_text((done.stdout + done.stderr)[-20000:])
    if (box.out / "eyes.npz").exists():
        shutil.copyfile(box.out / "eyes.npz", OUT / "raw/eyes.npz")
    return json.loads(path.read_text()) if path.exists() else {"ok": False, "error": f"no result, exit code {done.returncode}"}


def fly(box, name, cfg):
    controller, suite, make, args = FLY[name]
    case, t0 = make(*args), time.monotonic()
    job = {"key": name, "controller": controller, "suite": suite, "arm": "both", "seed": 1, "id": case["id"], "run": 1}
    record = box.run(job, case, LIMIT[suite])
    wall = round(time.monotonic() - t0, 1)
    if suite == "danger_v1":
        g = grade_danger(record)
        return {"ok": g["ok"], "truth": [k for k, v in record["truth"].items() if v], "judged_safe": record["judged_safe"], "wall_s": wall}
    g = grade_world(suite, case, record, cfg, Checker().boxes)
    return {k: g.get(k) for k in ("ok", "ending", "steps_done", "steps", "rules", "fails", "sim_s")} | {
        "wall_s": wall, "crash": record.get("crash"), "reasons": [e["reason"] for e in record["events"] if e.get("reason")],
        "max_hit_n": max(s["hit_n"] for s in record["samples"])}


def write(results, watch, code, error=None):
    done = {k: r for k, r in results.items()}
    need_ok = all(done.get(k, {}).get("ok") for k in NEED)
    teacher = [r["ok"] for k, r in done.items() if k.startswith("teacher_")]
    summary = {"code": code, "written": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ok": need_ok, "error": error, "lowest_free_ram_gb": round(watch.low, 2),
               "highest_vram_mb": watch.high, "sonar_range_m": done.get("sonar_range", {}).get("range_m"), "parts": done}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1))
    lines = ["# Run R1: first run in Gazebo", f"Code {code}, {summary['written']}. n = 1 per line unless it says otherwise. Development cases, not the exam. "
             "Position comes from the simulator; the sonar is geometry with assumed echo strengths, not acoustics.", "",
             f"- Needed parts passed: **{'yes' if need_ok else 'NO'}**" + (f" (stopped: {error})" if error else ""),
             f"- Sonar recognises a valve up to: **{summary['sonar_range_m']} m**",
             f"- Teacher: {sum(teacher)} of {len(teacher)}. Lowest free RAM {watch.low:.1f} GB, highest VRAM {watch.high} MB (whole machine)", "",
             "| Part | Passed | Details |", "|---|---|---|"]
    for k in [*MEASURE, *FLY]:
        r = done.get(k)
        rest = "" if r is None else ", ".join(f"{a}: {round(b, 3) if isinstance(b, float) else b}" for a, b in r.items() if a not in ("ok", "rows", "trace"))
        lines.append(f"| {k} | {'not run' if r is None else 'yes' if r['ok'] else 'NO'} | {rest.replace('|', '/')} |")
    (OUT / "SUMMARY.md").write_text("\n".join(lines) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only", default="")
    a = p.parse_args()
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        sys.exit("the machine lock is not held: use scripts/run_r1.sh")
    names = [n for n in a.only.split(",") if n] or [*MEASURE, *FLY]
    unknown = set(names) - {*MEASURE, *FLY}
    if unknown:
        sys.exit(f"unknown parts: {sorted(unknown)}")
    code, watch, results, error, box = code_id(), Watch(), {}, None, None
    watch.start()
    for n in [*MEASURE, *FLY]:
        f = OUT / "parts" / f"{n}.json"
        if f.exists() and (r := json.loads(f.read_text())).get("code") == code:
            results[n] = r["result"]
    try:
        if ram_free() < 2 or shutil.disk_usage(ROOT).free < 5e9:
            raise RuntimeError(f"not enough room: {ram_free():.1f} GB memory free")
        cfg = {**yaml.safe_load((ROOT / "config/exam.yaml").read_text())["problem_known"], "torque_max_nm": 0.6}
        box = GazeboBackend(raw=OUT / "raw")
        for n in names:
            if n in results and not a.only:
                continue
            try:
                r = measure(box, n) if n in MEASURE else fly(box, n, cfg)
            except Exception as e:
                r = {"ok": False, "error": type(e).__name__}
            results[n] = r
            (OUT / "parts").mkdir(parents=True, exist_ok=True)
            (OUT / "parts" / f"{n}.json").write_text(json.dumps({"code": code, "result": r}))
            print(f"{n}: {'ok' if r['ok'] else 'NOT OK'} {json.dumps({k: v for k, v in r.items() if k not in ('ok', 'rows', 'trace', 'table')})[:300]}", flush=True)
            write(results, watch, code)
    except BaseException as e:
        error = f"{type(e).__name__}: {e}"
        raise
    finally:
        watch.on = False
        if box:
            box.close()
        write(results, watch, code, error)
    return 0 if all(results.get(k, {}).get("ok") for k in NEED) else 1


if __name__ == "__main__":
    sys.exit(main())
