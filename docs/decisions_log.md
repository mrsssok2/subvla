# Small decisions made while the user was away
Started 2026-12-24. The user allowed: CPU work, Gazebo/GPU dev runs under the shared lock, `C:\subvla_unity`. Not allowed: Vast spending, the freeze, the held-out
exam, opening `heldout/`, changing an approved rule or threshold, pushing, deleting data.

| # | Decision | Reason |
|---|---|---|
| 1 | `min_free_gb` for Unity 15 -> 20 | The user's own stop line for C: |
| 2 | Order: Unity self-test first, then R1, while A8 is written in `scripts/` only | The self-test is short. R1 checks the code it runs with, so `subvla_core/` must not change during it |
