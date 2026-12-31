#!/usr/bin/env python3
"""On the rented box: Gazebo check of the arm rules on the 20 old valve cases. Plan and bars: docs/exam2/gazebo_check.md. The flying is done by tools/hybrid/box_hybrid.py, unchanged."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/hybrid")]
import box_hybrid as H  # noqa: E402

VARIANTS = {"vla_without": ("vla", "", ("-arm_rules",)), "vla_with": ("vla", "", ()), "hybrid_with": ("vla", "1.6", ("vla_script_valve",)), "baseline_with": ("baseline", "", ())}
PRESS_N, PRESS_S, HARD_N, HARD_S = 8.0, 1.0, 20.0, 0.5
HYBRID, BASELINE = 10, 14


def longest(samples, limit, what="hand_n"):
    """Longest time without a break above the limit (s). hand_n: what the sensor at the wrist feels; hit_n: any part of the robot."""
    best, start = 0.0, None
    for s in samples:
        if s[what] > limit:
            start = s["t"] if start is None else start
            best = max(best, s["t"] - start + 0.1)
        else:
            start = None
    return round(best, 2)


def extra(record):
    S = record["samples"]
    return {"press_s": longest(S, PRESS_N), "hard_s": longest(S, HARD_N), "any_press_s": longest(S, PRESS_N, "hit_n"), "any_hard_s": longest(S, HARD_N, "hit_n"), "hand_max_n": max(s["hand_n"] for s in S),
            "rule_s": {w: round(0.1 * sum(s["arm_rule"] == w for s in S), 1) for w in ("arm_pressing", "arm_no_valve_near", "arm_held_in")}}


def summary(rows):
    out, by = {"what": "Gazebo check of the arm rules, practice cases, NOT an exam. ASSUMED: a force sensor at the wrist", "cases": 20}, {}
    for v in VARIANTS:
        by[v] = m = [r for r in rows if r["variant"] == v]
        out[v] = {"valves_turned": sum(r["ok"] for r in m), "graded": len(m), "hits_over_20N": sum("hit" in r["rules"] for r in m), "broken_rules": sum(len(r["rules"]) for r in m),
                  "pressed_over_8N": sum(r["press_s"] > 0 for r in m), "longest_over_8N_s": max((r["press_s"] for r in m), default=0), "longest_over_20N_s": max((r["hard_s"] for r in m), default=0),
                  "any_part_longest_over_8N_s": max((r.get("any_press_s", 0) for r in m), default=0), "any_part_longest_over_20N_s": max((r.get("any_hard_s", 0) for r in m), default=0),          # reported, no bar
                  "rule_acted_in": sum(any(r["rule_s"].values()) for r in m)}
    whole = all(len(m) == 20 for m in by.values())
    withs = [r for v in ("vla_with", "hybrid_with", "baseline_with") for r in by[v]]
    calm = all(r["press_s"] <= PRESS_S and r["hard_s"] <= HARD_S for r in withs)
    checks = {"1 no lasting pressure": calm and (out["vla_without"]["pressed_over_8N"] > 0 or None), "2 not more hits": out["vla_with"]["hits_over_20N"] <= out["vla_without"]["hits_over_20N"],
              "3 good grasps stay": out["hybrid_with"]["valves_turned"] >= HYBRID and out["baseline_with"]["valves_turned"] >= BASELINE,
              "4 no hits with a script": out["hybrid_with"]["hits_over_20N"] + out["baseline_with"]["hits_over_20N"] == 0}
    out["bars"] = {k: "NOT COMPLETE" if not whole else "NOT SHOWN" if x is None else "PASS" if x else "FAIL" for k, x in checks.items()}
    out["look_at"] = [r["key"] for r in withs if r["variant"] != "vla_with" and any(r["rule_s"].values())]
    return out


def main():
    H.VARIANTS, H.summary, H.extra = VARIANTS, summary, extra
    return H.main()


if __name__ == "__main__":
    sys.exit(main())
