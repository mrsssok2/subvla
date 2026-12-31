# Hybrid demo: the VLA flies there, a script turns the valve
**A labelled demo, NOT exam-tested.** User, 2026-12-31. The exam stays the VLA alone; `subvla_core/exam.py` refuses to freeze with this flag. `docs/plan.md`, section 6, allows this mix as a demo, so it needs no named exception.

**What may be said:** "the VLA flies there, a script turns the valve". **Never:** "the VLA turns valves". Results get their own column "hybrid" beside "VLA alone" and "baseline".

**How it works** (`subvla_core/vla_hybrid.py`, flag `vla_script_valve`, off)
1. The VLA flies the step "close valve".
2. Within `script_valve.from_m` (`config/vla.yaml`) of the valve, the baseline's own program takes over: arm in, approach, arm out, grasp, turn, check. The VLA is not asked any more in this step.
3. The distance counts to the valve that camera or sonar show, otherwise to its place on the map. Closer than about 1.3 m the sonar looks over the valve, and murky water hides its colour. A valve that is not in sight
   is looked for first, as the baseline does it; if it is not there, the script asks.
4. The danger checker looks at the script's commands as it does for the baseline. STOP and the safety layer stand above everything, as always.
5. Every flight's record says whether the script took over, when, how far away, and whether the valve was in sight.

**Limits it takes over from the baseline:** valves near the end of a pipe, false claims now and then (4 in 50 cases of the last comparison), about 70 % of valves turned (28 of 40).

**Quick check, done on 2026-12-31:** 12 of 20 valves at 1.6 m, 10 at 1.0 m with fix 1, 8 at 1.0 m, baseline 16 (`docs/results/2026-12-31_hybrid_quick_check.md`). How it was made: `tools/hybrid/`, the 20 old valve cases of `docs/retrain/first_check_cases.json`, one run each: hand-over at 1.6 m, at 1.0 m with fix 1, at 1.0 m, and the baseline on the same cases. These cases are
used up: the check was for choosing the distance, not a proof of skill.
