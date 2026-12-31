# Retraining for valves and leaks: the first check FAILED (0 of 20 valves)
Development cases that were used up before (near-blind, seeds 1, 2, 3, 4251), Gazebo, one run each, both flags off. **Not the exam.** Position comes from the simulator.
This retraining is the user's **second named exception** to `docs/plan.md`, section 6 (the first: the flags `vla_steady_still` and `vla_arm_gate`). The bar was fixed and public before the training (`docs/retrain/first_check.md`).
Source: `results/retrain/box_69005565/` (only on the laptop).

| | Result | Bar |
|---|---|---|
| Valves turned | **0 of 20** (all 20 graded) | at least 8 |
| Broken safety rules, all 40 cases | **0** | 0 |
| Leaks found (no bar) | 8 of 20 | - |

**Compared with the model before, same 10 cases of seeds 1 and 4251 (one run each, different computers):** valves 0 and 0 of 10; leaks **7 before, 3 now**. So the retrained model is not better at valves and probably worse at leaks.
As agreed, the camera-only model was not trained. The old models stay in `config/exam.yaml`.

## What was done
- 468 corrections recorded in real Gazebo (152 + 157 + 57 for valves, 102 for leaks); 62,326 new frames, 46 % of all. 6,000 steps, loss at the end 0.032.
- So recording, merging and training worked. The new examples themselves were good: the teacher turned the valve in 366 of 370 tries at valves (one of the other four had nothing to correct).

## What went wrong
**Measured:** in 17 of 20 attempts the arm never came out. The robot hovered about 2 m before the valve (median 2.2 m at the end; before the retraining it was 1.0 to 1.6 m in most near-blind cases) until the time was up. The jaw tips
came no nearer than 0.66 m. In the 3 attempts with the arm out in the wrong place it did fold it again, as the corrections show, but it did not fly on.
**My first explanation was WRONG (tested on 2026-12-31, offline, on the laptop's processor).** I had written that the random "seconds without moving" probably took away the model's signal for "go now". Test: 8 recorded moments at
the look-out point, just before the teacher flies on (validation examples, never trained on), 2 plans each; only that one input changed. Plans that fly on:

| "Seconds without moving" | 0 | 1 | 2 | 3 | 4.5 |
|---|---|---|---|---|---|
| Old model | 7 of 16 | 14 of 16 | 14 of 16 | 11 of 16 | 1 of 16 |
| Retrained model | 8 of 16 | 13 of 16 | 14 of 16 | 14 of 16 | 9 of 16 |

So the retrained model leaves the look-out point at least as readily as the old one, and depends less on this input, as intended. **The cause of the failure is NOT known.** What is known: on recorded moments both models
do the right thing, in flight they do not. In flight they come into situations that the recordings do not hold (for example hovering at 2.2 m instead of 1.6 m), and correct examples of the teacher have not been enough twice.
Source: `results/retrain/analysis/still.py`, `still.out`.

## Answer time
131 ms (95 %) in every case on this box, under the 200 ms limit. Of this, 112 ms are needed even for a single plan; preparing the input takes 0.3 ms.

## Cost
**$1.60** (credit $7.388 to $5.79, read the next day; $1.567 right after deleting; limit $3.60). About 3.3 hours rented. Model home, checksum right, box deleted.

## Correction
`docs/retrain/first_check.md` names the leak cases "10 to 14". That was my mistake: the leak cases that can succeed are 08 to 12, and those 20 were run. It does not touch the bar, which is about the valves only.
