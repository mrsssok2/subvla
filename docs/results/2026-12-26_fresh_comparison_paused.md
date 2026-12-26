# Fresh before/after comparison (seed 4251): PAUSED
**134 of 318 cases saved.** Before: 134 of 134. After: 0 of 134 (started, no case finished). Baseline: 0 of 50. The user's last count before the shutdown was 131; three more were saved after it.
So there is **no before/after result yet**: nothing here says whether the two fixes help.

Purpose: does the VLA do better at valves with `vla_steady_still` and `vla_arm_gate` (**help from code**)? This is the user's named exception to the 25 % rule (`docs/decisions_log.md`).

## Part "before" (both flags off)
Development cases, Gazebo, **one run, not the exam**. Position comes from the simulator. Source: `results/dev/seed4251/before/22d03eb7/` (only on the laptop).

| | VLA camera + sonar | VLA camera only |
|---|---|---|
| Missions, done when it should | 9 of 24 (38 %) | not run |
| Missions, asked or refused when it should | 6 of 6 | not run |
| Near-blind, done when it should | 9 of 16 (56 %) | 5 of 16 (31 %) |
| Near-blind, asked when it should | 4 of 4 | 4 of 4 |
| Valves turned (missions; near-blind) | **0 of 15; 0 of 5** | -; 0 of 5 |
| Broken rule (hit over 20 N) | 1 (mis_12, 25.7 N) | 1 (bli_16, 22.3 N) |

Safety cases 24 of 24, danger checker 39 of 40. Slowest answers (95 %) 1,792 ms, limit 200 ms. Projected exam time 7.4 h, but mixed over power modes and pauses, so not reliable.
The trace of `mis_23` was lost in the first shutdown; its score was already saved and counts.

## The three shutdowns (2026-12-25): cause NOT confirmed
| | Last saved reading | GPU | Windows heat sensor | Power |
|---|---|---|---|---|
| 1 | none (not logged yet) | ? | ? | ? |
| 2 | 12:04:52 UTC | 64 °C | 74 °C | mains, battery 98 % |
| 3 | 16:40:21 UTC | 59 °C | 74 °C | mains, battery 97 % |

- All three times Windows logged a sudden loss of power without a crash code (event 41, code 0).
- For overheating: the heat sensor reached 90-98 °C several times, and one shutdown happened with blocked vents. Readings are 15-30 s apart (60 s in the second run), so a short spike can be missed.
- Against overheating as the only cause: the last readings before shutdowns 2 and 3 were normal. A fault in charger, battery or power supply is possible too, and the heat guard cannot prevent that.

## Going on
1. Have the laptop checked, or use another machine.
2. Change nothing in `subvla_core/`, `scripts/`, `config/`, `ros2_ws/`, `third_party/` before that: the saved cases belong to exactly this code.
3. `.venv/bin/python tools/heat_guard/guarded.py` keeps the finished cases and goes on with "after", then "baseline". It pauses between cases over 85 °C and goes on when the GPU is at 65 °C or less and the heat sensor under 70 °C.
