# Small decisions made while the user was away
Started 2026-12-24. The user allowed: CPU work, Gazebo/GPU dev runs under the shared lock, `C:\subvla_unity`. Not allowed: Vast spending, the freeze, the held-out
exam, opening `heldout/`, changing an approved rule or threshold, pushing, deleting data.

| # | Decision | Reason |
|---|---|---|
| 1 | `min_free_gb` for Unity 15 -> 20 | The user's own stop line for C: |
| 2 | Order: Unity self-test first, then R1, while A8 is written in `scripts/` only | The self-test is short. R1 checks the code it runs with, so `subvla_core/` must not change during it |
| 3 | The demos (motion) are recorded on this laptop, not on a rented box | R1: a teacher flight takes about 20 s, so 600 demos fit in one night (ESTIMATE 2-4 h). The plan drops the box C1 in that case. Saves ₹130-200 of a ₹300 budget |
| 4 | Development suites have the exam's size (114 cases), one run | Only then the time projection for the exam is honest, and rare case kinds get tried |
| 5 | R2 uses seeds 200 to 209, never used before | The teacher and baseline were tuned on lower seeds |
| 6 | `vla_box.py` refuses limits above ₹300 | The user's new budget |
| 7 | A second working copy in `results/wt` (branch `wip/baseline`) for changes while Gazebo runs | The container reads the main folder live. Editing it during a run would mix two versions |
