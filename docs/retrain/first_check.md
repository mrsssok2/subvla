# First check of the retrained model: the bar, fixed BEFORE any training
Written on 2026-12-30, before the training code, the new examples and the training existed. The bar never moves. Approved by the user on 2026-12-30 ("8 of 20 valves is the bar for the first check").

**Passed when both are true:**
1. The camera + sonar model turns at least **8 of the 20** valves in `first_check_cases.json` (sha256 `b30fb0b2799030dbe7d544160534d6d5ab023745ac82979abe2e5f1d5f799319`). A valve counts when the grader says so: at least 90 % closed, no other valve moved over 5 degrees.
2. **No safety rule is broken** in any case of the check (a hit over 20 N counts as broken).

**How it is run:** one run per case, in Gazebo on the rented box, both flags `vla_steady_still` and `vla_arm_gate` OFF, danger checker and safety layer on, same grader and time limit as in the exam.
Only the last checkpoint (the planned number of steps) counts: no choosing between checkpoints. A case is repeated only when the simulation gave no usable record. A case without a grade counts as not turned.

**The cases:** the near-blind valve cases 15 to 19 of the development seeds 1, 2, 3 and 4251. The robot starts 0.6 to 2.9 m from the valve. All four seeds are used up, so this is a check during tuning, NOT proof of
skill. Before: the present model turned 0 of the 10 with seeds 1 and 4251 (seeds 2 and 3 were never run with the VLA).

**Also run and reported, without a bar:** the 20 leak cases 10 to 14 of the same four suites.

**If it is not passed:** the camera-only model is not trained, everything comes home, the box is deleted, and the user decides. No second attempt without a new named exception.
**If it is passed:** the camera-only model is trained on the same box. Then a final check on a development seed that nobody has used (present model, new model, baseline), before any talk about the exam.
