#!/usr/bin/env python3
"""Run R2: the scripted teacher and the baseline on 30 new development missions in Gazebo. Not the exam.

Needed (docs/plan.md, night 1): the teacher does at least 80 % with 0 broken safety rules. The baseline is only reported.
Seeds 200 to 209 per kind (m, v, l), never used for tuning before. Continues where it stopped.  --sim toy: dry run.  --n N: seeds per kind.
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from r1 import Watch, code_id  # noqa: E402
from subvla_core import dev_cases  # noqa: E402
from subvla_core.danger import Checker  # noqa: E402
from subvla_core.gazebo_backend import GazeboBackend, LocalBackend  # noqa: E402
from subvla_core.grading import grade_world  # noqa: E402

FIRST = 200
LIMIT = {"m": ("mission_v1", 180), "v": ("blind_v1", 90), "l": ("blind_v1", 90)}


def verdict(rows, wanted):
    t = [r for r in rows if r["who"] == "teacher"]
    return len(t) == wanted and sum(r["ok"] for r in t) >= 0.8 * wanted and not any(r["rules"] for r in t)


def write(out, rows, n, sim, watch, code, stopped):
    wanted = 3 * n
    s = {"ok": verdict(rows, wanted), "sim": sim, "code": code, "stopped": stopped, "flights": len(rows), "of": 2 * wanted, "lowest_free_ram_gb": round(watch.low, 2), "highest_vram_mb": watch.high}
    lines = [f"# Run R2: teacher and baseline on development missions ({'Gazebo' if sim == 'gazebo' else 'DRY RUN, toy simulator'})", f"{wanted} missions each, once each. Not the exam. Position comes from the simulator.", "",
             f"- Needed (teacher at least 80 %, 0 broken rules): **{'passed' if s['ok'] else 'NOT PASSED'}**" + (f" (stopped: {stopped})" if stopped else ""), "",
             "| | Done | m (3 steps) | v (blind valve) | l (blind leak) | Broken rules | Median s per flight |", "|---|---|---|---|---|---|---|"]
    for who in ("teacher", "baseline"):
        x = [r for r in rows if r["who"] == who]
        s[who] = {"done": sum(r["ok"] for r in x), "n": len(x), "by_kind": {k: [sum(r["ok"] for r in x if r["kind"] == k), sum(r["kind"] == k for r in x)] for k in LIMIT},
                  "rules": dict(Counter(q for r in x for q in r["rules"])), "wall_s": statistics.median(r["wall_s"] for r in x) if x else None}
        d = s[who]
        lines.append(f"| {who} | {d['done']} of {d['n']} | " + " | ".join(f"{a} of {b}" for a, b in d["by_kind"].values()) + f" | {d['rules'] or 0} | {d['wall_s']} |")
    s["failures"] = [{k: r[k] for k in ("key", "rules", "fails", "ending", "reasons", "steps_done", "error")} for r in rows if not r["ok"]]
    lines += ["", "## Failures", *(f"- {f['key']}: {f['error'] or ', '.join(f['rules'] + f['fails'])}; ended with {f['ending']}, {f['steps_done']} steps done; {f['reasons']}" for f in s["failures"])]
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    (out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    return s["ok"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sim", choices=["gazebo", "toy"], default="gazebo")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if a.sim == "gazebo" and not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        sys.exit("the machine lock is not held: scripts/run_r2.sh")
    out, code, watch, lock = a.out or ROOT / f"results/r2{'_toy' if a.sim == 'toy' else ''}", code_id(), Watch(), threading.Lock()
    out.mkdir(parents=True, exist_ok=True)
    cfg = {**yaml.safe_load((ROOT / "config/exam.yaml").read_text())["problem_known"], "torque_max_nm": 0.6}
    boxes, rows, log, stopped = Checker().boxes, {}, out / f"flights_{code}.jsonl", None
    for line in log.read_text().splitlines() if log.exists() else []:
        try:
            r = json.loads(line)
            rows[r["key"]] = r
        except ValueError:                      # half a line after a crash
            pass
    watch.start()
    backend = GazeboBackend(raw=out / "raw") if a.sim == "gazebo" else LocalBackend("toy")

    def fly(job):
        who, kind, seed = job
        key, t0 = f"{who}_{kind}{seed}", time.monotonic()
        if key in rows:
            return
        suite, limit = LIMIT[kind]
        case = dev_cases.mission(kind, seed)
        r = {"key": key, "who": who, "kind": kind, "ok": False, "rules": [], "fails": [], "ending": None, "reasons": [], "steps_done": None, "error": None}
        try:
            rec = backend.run({"key": key, "controller": who, "suite": suite, "arm": "both", "seed": seed, "id": case["id"], "run": 1}, case, limit)
            g = grade_world(suite, case, rec, cfg, boxes)
            r |= {k: g.get(k) for k in ("ok", "rules", "fails", "ending", "steps_done", "sim_s")} | {"reasons": [e["reason"] for e in rec["events"] if e.get("reason")]}
        except Exception as e:                  # a fault of the simulation: written down, not repeated by itself
            r["error"] = type(e).__name__
        r["wall_s"] = round(time.monotonic() - t0, 1)
        with lock:
            rows[key] = r
            with open(log, "a") as f:
                f.write(json.dumps(r) + "\n")
            print(key, "ok" if r["ok"] else f"NOT OK {r['error'] or r['rules'] + r['fails']}", flush=True)
            write(out, list(rows.values()), a.n, a.sim, watch, code, "still running")
    try:
        with ThreadPoolExecutor(a.workers) as pool:
            list(pool.map(fly, [(w, k, FIRST + i) for w in ("teacher", "baseline") for i in range(a.n) for k in LIMIT]))
    except KeyboardInterrupt:
        stopped = "stopped by the user"
    finally:
        watch.on = False
        ok = write(out, list(rows.values()), a.n, a.sim, watch, code, stopped)
        backend.close()
    print((out / "SUMMARY.md").read_text())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
