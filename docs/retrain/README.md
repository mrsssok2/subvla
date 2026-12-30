# Retraining for valves and leaks (second named exception, user 2026-12-30)
**Idea:** the old 603 examples show a teacher that never makes a mistake. The new ones begin in the middle of a mistake, and the teacher shows the way out. For example: the arm is out 1.3 m before the valve;
the teacher folds it, flies on, puts it out at the valve and turns.

| Examples | Who flies first | Wanted |
|---|---|---|
| Valve | today's VLA, until a random moment or until it asks | 150 |
| Valve | a script: arm already out, 0.7-1.6 m before and up to 0.6 m beside the valve | 150 |
| Valve | a script: close by (0.25-1.0 m), arm folded | 50 |
| Leak | today's VLA | 100 |

Only the teacher's part is recorded. Random cases with new seeds, never development or exam cases. Gazebo pictures only (Unity needs the laptop).
Both models go on from 9,500 steps for 6,000 more, on old and new examples together. In half of the samples "seconds without moving" is random.

| Part | File |
|---|---|
| Take-over, scripted mistakes, the correcting teacher | `subvla_core/takeover.py`, tests `tests/test_takeover.py` |
| Whole run on the box | `tools/retrain/box_retrain.py` |
| Laptop side: pack, prices, rent, resume, clean | `tools/retrain/retrain.py` (renting code from `tools/vast_compare/compare.py`) |
| Check with the real LeRobot code and model, no training | `tools/retrain/check_image.py FOLDER_WITH_CORRECTIONS` |
| The bar, fixed before | `docs/retrain/first_check.md` |

**Tested on the laptop (2026-12-30), toy simulator, no training:** 16 of 17 corrections usable; whole run rehearsed with a stand-in model; 8 toy corrections merged with the real 74,618 old frames, everything stays
together; the real model fits the merged data (loss 0.037 on 6 old samples, 0.113 on 6 corrections).
**NOT tested:** the correcting teacher in real Gazebo (the box stops after 12 tries if under 40 % are usable), a training step with the merged data, the box as a whole.
