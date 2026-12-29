# Smoke test on a rented box (2026-12-29): passed
**What it shows:** the whole system runs on Vast. **What it does not show:** anything about valves, or whether the two fixes help. Old development cases (seed 1), one run each, both flags off.
Position comes from the simulator. Source: `results/vast_compare/box_68797119/` (only on the laptop).

| Case | Vast | Laptop (25 December) | Answer time (95 %) on Vast |
|---|---|---|---|
| Mission mis_00, VLA | correct | correct | 178 ms |
| Near-blind bli_00, VLA | correct | correct | 179 ms |
| Spoken mission mis_01, VLA | correct | correct | 148 ms |
| Mission mis_00, baseline | correct | correct | 8 ms |

- Both models are byte-identical to the laptop's. Gazebo drew on the RTX 4090. Answers were under the 200 ms limit in all 3 VLA cases (laptop: 0.7 to 1.8 s with the corrected measurement).
- Box: RTX 4090, Xeon Gold 6530, South Korea, $0.414 per hour. Gazebo there is slightly newer than on the laptop.
- **Real cost: $0.391** (credit $1.6991 to $1.3085, read 2 minutes after deleting, both attempts, limit $0.75). About 50 minutes rented; the upload took about 47 of them (VPN drops), installing 3, the test 2.
- First attempt: a host whose own Docker was broken; deleted after about 2 minutes, under $0.001.

**Pace without loading the models:** 0.52 s per simulated second for the VLA (2 cases), 0.28 for the baseline (1 case). ESTIMATE for the comparison (318 cases): 1.3 to 2.0 h of flying.
The file `smoke_summary.json` says 2.62 h, because it wrongly counted the loading of the models. Corrected in `box_run.py`.
