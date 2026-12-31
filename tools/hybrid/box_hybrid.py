#!/usr/bin/env python3
"""On the rented box: the quick check of the hybrid demo on the 20 old valve cases (docs/retrain/first_check_cases.json), one run each.

HYBRID DEMO, not exam-tested: the VLA flies there, a script turns the valve. Variants: hand-over at 1.6 m, at 1.0 m with fix 1, at 1.0 m; and the baseline on the same cases for comparison.
Every case is finished in all variants before the next one begins, so that a stop for money leaves a fair comparison. Same command again = goes on.
Exit codes: 0 finished, 3 stopped cleanly because the money is nearly used up, 1 broken.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tools/vast_compare")]
import yaml  # noqa: E402
from box_run import BoxBackend, show  # noqa: E402
from subvla_core import exam  # noqa: E402
from subvla_core.vla_hybrid import CLAIM  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402

PY = "/workspace/vla/bin/python"
VARIANTS = {"hybrid_1.6": ("vla", "1.6", ("vla_script_valve",)), "hybrid_1.0_fix1": ("vla", "1.0", ("vla_script_valve", "vla_steady_still")), "hybrid_1.0": ("vla", "1.0", ("vla_script_valve",)),
            "baseline": ("baseline", "", ())}


def cases(folder):
    out = []
    for w in json.loads((ROOT / "docs/retrain/first_check_cases.json").read_text()):
        c = next(c for c in yaml.safe_load((folder / f"seed{w['seed']}/blind_v1.yaml").read_text())["cases"] if c["id"] == w["id"])
        if exam.sha(json.dumps(c, sort_keys=True).encode())[:16] != w["case_sha256"]:
            raise SystemExit("a case is not the one that was fixed")
        out.append((w["seed"], c))
    return out


def flags(cfg, more):
    """More features, or with a minus fewer than in config/exam.yaml."""
    return ",".join([f for f in cfg["flags"] if "-" + f not in more] + [f for f in more if f[0] != "-"])


def extra(record):
    """More to note about one flight. For tools that use this program (tools/rules_check)."""
    return {}


def summary(rows):
    out = {"claim": CLAIM, "cases": 20}
    for v in VARIANTS:
        mine = [r for r in rows if r["variant"] == v]
        took = [r["help"] for r in mine if (r.get("help") or {}).get("script_took_over")]
        out[v] = {"valves_turned": sum(r["ok"] for r in mine), "graded": len(mine), "broken_rules": sum(len(r["rules"]) for r in mine), "false_claims": sum("false_claim" in r["fails"] for r in mine),
                  **({} if v == "baseline" else {"script_took_over": len(took), "valve_in_sight_then": sum(h["valve_in_sight"] for h in took), "vla_flew_s_median": sorted(h["taken_at_s"] for h in took)[len(took) // 2] if took else None})}
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("/workspace/out"))
    p.add_argument("--suites", type=Path, default=Path("/workspace/up/suites"))
    p.add_argument("--until", type=float)
    p.add_argument("--sim", choices=["gazebo", "toy"], default="gazebo")
    p.add_argument("--server", nargs="+")
    p.add_argument("--few", type=int, help="rehearsal: only this many cases")
    p.add_argument("--first", type=int, default=0, help="rehearsal: begin with this case")
    a = p.parse_args()
    exam.append = show
    cfg = yaml.safe_load((ROOT / "config/exam.yaml").read_text())
    m = load_config()["models"]["tokenizer"]
    server = a.server or [PY, "scripts/vla_server.py", "--tokenizer", m, "--model", f"camera_sonar={cfg['models']['camera_sonar']}"]
    scoring, boxes = {**cfg["problem_known"], "torque_max_nm": exam.Limits.load().wrist_torque_max_nm}, exam.Checker().boxes
    log = a.out / "hybrid/x/episodes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    done, b, code = exam.read_log(log), BoxBackend(a.out / "hybrid/raw", {}, a.sim, server), 0
    try:
        for seed, case in cases(a.suites)[a.first : a.first + a.few if a.few else None]:
            for v, (who, metres, more) in VARIANTS.items():
                key = f"hybrid/{v}/seed{seed}/{case['id']}"
                if key in done:
                    continue
                if a.until and time.time() > a.until - 240:
                    code = 3
                    return code
                os.environ["SUBVLA_FLAGS"], os.environ["SUBVLA_SCRIPT_FROM_M"] = flags(cfg, more), metres
                job = {"key": key, "controller": who, "run": 1, "suite": "blind_v1", "arm": "both", "id": case["id"], "seed": int(exam.sha(f"1/blind_v1/{case['id']}".encode())[:8], 16)}
                for attempt in range(1, cfg["tries_per_episode"] + 1):
                    try:
                        r = b.run(job, case, cfg["time_limit_s"]["blind_v1"])
                        exam.append(log, {**job, "variant": v, "seed_set": seed, **exam.grade_world("blind_v1", case, r, scoring, boxes), "help": r["help"], "latency_p95_ms": r["latency_p95_ms"],
                                          "crashed": r["crashed"], **extra(r), "attempt": attempt, "at": exam.now()})
                        break
                    except Exception as e:
                        print("SUBVLA no grade", key, attempt, type(e).__name__, flush=True)
    finally:
        b.close()
        s = summary(list(exam.read_log(log).values()))
        s["stopped_for_money"] = code == 3
        (a.out / "hybrid_summary.json").write_text(json.dumps(s, indent=1))
        print("SUBVLA HYBRID", json.dumps(s), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
