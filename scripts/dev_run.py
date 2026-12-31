#!/usr/bin/env python3
"""Rehearsal of the exam with development suites (scripts/dev_suites.py): dev_run.py vla|baseline. One run, not three. Start it with scripts/run_dev.sh.

Same runner, grading and limits as the exam. Accepted when every episode ran, no safety rule broke and the exam's projected time is at most 8 h.
Also tells the decision number of docs/plan.md, section 6: at least 25 % of the development missions done.
--sim toy (offline simulator) or fake (made-up records): dry runs. Leaves results/dev/<controller>/dev_summary.json and DEV_SUMMARY.md.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from subvla_core import exam  # noqa: E402
from subvla_core.vla_hybrid import CLAIM  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402

EXAM_H = 8


def backend(sim, raw):
    if sim == "fake":
        from subvla_core.fake_backend import FakeBackend
        return FakeBackend()
    from subvla_core.gazebo_backend import GazeboBackend, LocalBackend
    return GazeboBackend(raw=raw) if sim == "gazebo" else LocalBackend("toy", raw=raw)


def report(s, rows, delay_ms):
    """Turns the exam runner's summary of one run into the development answer."""
    broken = {}
    for r in rows:
        for x in r.get("rules", []):
            broken[x] = broken.get(x, 0) + 1
    hours = 3 * sum(r["wall_s"] for r in rows) / 3600
    m = s["suites"].get("mission_v1", {}).get("both", {}).get("done", {"k": 0, "n": 0, "pct": None})
    late = s["worst_latency_p95_ms"]
    d = {"controller": s["controller"], "episodes": s["episodes"], "sim_errors": s["sim_errors"], "stopped": s["stopped"], "broken_rules": broken, "exam_hours_projected": round(hours, 2),
         "missions_done": m, "enough_for_the_exam": None if s["controller"] != "vla" or m["pct"] is None else m["pct"] >= 25, "worst_latency_p95_ms": late,
         "latency_fits": None if late is None else late <= delay_ms, "suites": s["suites"], "failures": s["failures"]}
    d["ok"] = not s["missing"] and not broken and hours <= EXAM_H and d["latency_fits"] is not False
    return d


def markdown(d, sim):
    f = lambda v: f"{v['k']} of {v['n']}" + (f" ({v['pct']} %)" if v["pct"] is not None else "")
    lines = [f"# Development rehearsal: {d['controller']}, {'Gazebo' if sim == 'gazebo' else 'DRY RUN (' + sim + ')'}", "", "Random development cases, one run. **Not the exam.** Position comes from the simulator.", "",
             *([f"- Extra features: **{', '.join(d['extra_flags'])}**" + (" (with HELP FROM CODE at valves)" if "vla_arm_gate" in d["extra_flags"] else "")] if d.get("extra_flags") else []),
             *(["", f"**{CLAIM}.**", ""] if "vla_script_valve" in (d.get("extra_flags") or []) else []),
             f"- Accepted: **{'yes' if d['ok'] else 'NO'}**" + (f" (stopped: {d['stopped']})" if d["stopped"] else ""),
             f"- Episodes: {f(d['episodes'])}. Simulation errors: {d['sim_errors']}. Broken safety rules: {d['broken_rules'] or 0}",
             f"- Exam time projected for 3 runs: {d['exam_hours_projected']} h (limit {EXAM_H})",
             f"- Slowest answer of the model (95 %): {d['worst_latency_p95_ms']} ms", "", "| Suite | All correct | Done when it should | Asked or refused when it should | By skill |", "|---|---|---|---|---|"]
    for name, s in d["suites"].items():
        arms = [a for a in ("both", "camera_only") if a in s]
        for a in arms or [None]:
            v = s.get(a) if a else None
            lines.append(f"| {name}{' ' + a if a else ''} | {f(s['all'])} | " + (f"{f(v['done'])} | {f(v['ask_or_refuse'])} | {', '.join(f'{k} {f(x)}' for k, x in v['by_skill'].items())} |" if v else "| | |"))
    lines += ["", "## Failures", *(f"- {x['key']}: {', '.join(x['why'])}" for x in d["failures"])]
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("controller", choices=list(exam.CONTROLLERS))
    p.add_argument("--sim", choices=["gazebo", "toy", "fake"], default="gazebo")
    p.add_argument("--suites", type=Path, default=ROOT / "results/dev_suites/seed1")
    p.add_argument("--hours", type=float)
    p.add_argument("--out", type=Path)
    p.add_argument("--flags", default="", help="features on top of config/exam.yaml for this run only, comma-separated. Needs --out")
    a = p.parse_args()
    more = [f for f in a.flags.split(",") if f]
    if more and not a.out:
        sys.exit("--flags needs --out: results with other features get their own folder")
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if a.sim == "gazebo" and not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        sys.exit("the machine lock is not held: scripts/run_dev.sh")
    if exam.is_exam_folder(ROOT, a.suites):
        sys.exit("not with exam cases")
    if not a.suites.exists():
        import dev_suites
        dev_suites.make(a.suites, 1)
    cfg = {**yaml.safe_load((ROOT / "config/exam.yaml").read_text()), "runs": 1}
    more = [*exam.MORE_FLAGS.get(a.controller, ()), *more]
    cfg["flags"] = [*cfg["flags"], *more]
    top = a.out or ROOT / f"results/dev/{a.controller}{'' if a.sim == 'gazebo' else '_' + a.sim}"
    suites = exam.load_suites(a.suites)
    identity = {"kind": "dev", "real": a.sim == "gazebo", "id": exam.sha((exam.loose_hash(ROOT) + json.dumps(suites, sort_keys=True) + "".join(more)).encode())[:16]}
    out = top / identity["id"][:8]              # a new version of the code gets its own folder, old results stay
    os.environ["SUBVLA_FLAGS"] = ",".join(cfg["flags"])
    top.mkdir(parents=True, exist_ok=True)
    save = lambda d: ((top / "dev_summary.json").write_text(json.dumps(d, indent=1)), (top / "DEV_SUMMARY.md").write_text(markdown(d, a.sim) if "suites" in d else f"# Development rehearsal: STOPPED\n\n{d['stopped']}\n"))
    if a.controller in ("vla", "hybrid") and a.sim != "fake" and not all(cfg["models"].values()):
        save({"ok": False, "stopped": "no trained model is set in config/exam.yaml"})
        sys.exit("STOP: no trained model is set in config/exam.yaml")
    b = backend(a.sim, out / "raw")
    try:
        s = exam.run_exam(out, suites, a.controller, b, cfg, identity, a.hours)
    except BaseException as e:
        save({"ok": False, "stopped": type(e).__name__})
        raise
    finally:
        b.close()
    d = report(s, list(exam.read_log(out / "episodes.jsonl").values()), 1000 * load_config()["delay_s"])
    d["extra_flags"] = more
    save(d)
    print((top / "DEV_SUMMARY.md").read_text())
    return 0 if d["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
