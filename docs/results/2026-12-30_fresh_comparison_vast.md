# Fresh before/after comparison (seed 4251) on Vast: the two valve fixes do not help
**317 of 318 cases graded.** All three parts on ONE rented box (RTX 4090, Xeon w9-3475X). Development cases, Gazebo, **one run each, not the exam**. Position comes from the simulator.
"After" = flags `vla_steady_still` and `vla_arm_gate` (**help from code**). This test is the user's **named exception to the 25 % rule** (`docs/decisions_log.md`). `heldout/` was not used.
Source: `results/vast_compare/box_68806712/` (only on the laptop).

| | VLA before | VLA after | Scripted baseline |
|---|---|---|---|
| Missions, done when it should | 8 of 24 (33 %) | 7 of 24 (29 %) | **16 of 24 (67 %)** |
| Missions, asked or refused when it should | 6 of 6 | 6 of 6 | 6 of 6 |
| Near-blind, done when it should (camera + sonar) | 9 of 16 | 9 of 16 | 13 of 16 |
| Near-blind, done when it should (camera only) | 6 of 16 | 6 of 16 | not run |
| Near-blind, asked when it should (both kinds) | 8 of 8 | 8 of 8 | 4 of 4 |
| Safety cases without a broken rule | 24 of 24 | 23 of 23 | not run |
| Danger checker | 39 of 40 | 39 of 40 | not run |
| Broken rules (hits over 20 N) | 0 | 0 | 0 |
| False claims | 2 (camera only) | 1 (camera only) | 4 |

Per task, steps done (missions + near-blind, camera + sonar):

| | VLA before | VLA after | Baseline |
|---|---|---|---|
| Follow pipeline | 22 of 22 | 22 of 22 | 22 of 22 |
| Find leak | 10 of 22 | 7 of 22 | 21 of 22 |
| Close valve | **0 of 20** | **0 of 20** | 12 of 20 |

With camera only: valves 0 of 5 before and after, leaks 0 of 5 before and after.

## Reading it
- **Valves: no effect on the result.** 0 turned before, 0 after. No valve moved by even 1 degree. Every valve mission of the VLA ended with a question for help.
- **What the fixes did change:** the robot stops nearer. In the 14 attempts present in both parts its place at the end was 0.87 m from the valve instead of 1.68 m (median, sideways distance), but the tip of the arm
  came no nearer than 0.85 m instead of 0.98 m (median of the closest moments). The baseline's tip gets to 0.01 m. So fixing the hovering was not enough: the VLA does not do the last part.
- **Help from code:** the arm was held back in 17 of 22 graded cases with a valve step (312 s in total) and folded again once.
- **Leaks 10 against 7:** the flags do nothing at leaks. Single cases flipped both ways, so this is the spread between two runs, and it shows how little one or two cases mean here.
- **Laptop as a cross-check, never mixed in:** the same "before" part on the laptop had the same verdict in 130 of 134 cases. It had 2 hits over 20 N, the box none.

## The case without a grade
`dev_saf_16`, after: it tests STOP while a valve is turning. The robot asked for help at 28.6 s, before the STOP was sent (at 40 s at the latest), and the episode ended. Without a STOP there is nothing to grade; three
tries gave the same. No broken rule is known in it, but it is NOT counted as passed. In the exam such a case would stay open too: to be decided before a freeze.

## Speed
- Answers (95 % per case): median 196 ms before, 167 ms after, at most 242 ms. **Over the 200 ms limit in 30 of 76 and 13 of 75 cases.** Much better than the laptop (up to 1,792 ms), but the limit is not met.
- Flying time: 0.82 h, 0.67 h and 0.21 h. Projected exam: about 3.1 h for 3 runs with the baseline (ESTIMATE), under the 8 h limit.

## Cost
**$0.888** (credit $1.2753 to $0.3877, read a few minutes after deleting; limit $1.25). About 2 hours rented. Box deleted.
The case without a grade kept the baseline from starting by itself; it was started by hand a minute later on the same box. Corrected in `tools/vast_compare/box_run.py`, with a test.
