# Gazebo check of the arm rules: all four bars passed, but the rule had a mistake and has a blind spot
2026-12-31, 80 flights, 20 old practice cases, one flight each per version. **Practice, not an exam.** Position comes from the simulator. **ASSUMED: a force sensor at the robot's wrist.** Bars fixed before the run: `docs/exam2/gazebo_check.md`.
Machine: RTX 4090, Ryzen 9 7900X. No crash, no repeated flight, slowest answer 151 ms (limit 200). Credit $4.258 to $4.003 = **$0.26** (limit $0.60; the last cents may be booked later). Box deleted. Source: `results/rules_check/box_69164478/` (only on the laptop).

| | VLA alone, rule off | VLA alone, rule on | Hybrid, rule on | Baseline, rule on |
|---|---|---|---|---|
| Valves turned | 0 of 20 | 0 of 20 | 13 of 20 (before, rule off: 12) | 14 of 20 (before, rule off: 16) |
| Hits over 20 N | 1 | 0 | 0 | 0 |
| Flights with more than 8 N at the hand | 3 | 0 | 0 | 1 (0.1 s) |
| Longest time over 8 N at the hand | 6.0 s | 0 | 0 | 0.1 s |

| Bar | Result |
|---|---|
| 1. No lasting pressure at the hand | PASS |
| 2. Not more hits than without the rule | PASS (0 against 1: small numbers) |
| 3. Good grasps stay: hybrid at least 10, baseline at least 14 | PASS (the baseline exactly at the bar) |
| 4. No hits in hybrid and baseline | PASS |

## What the close look showed
1. **A mistake in the rule, repaired.** `4251/dev_bli_16`, baseline: the arm was taken in again and again until the time was up; before, this valve was turned. The rule measured where the hand was while the arm was still unfolding, not where it was going to work (0.69 m, allowed).
   Now the working place counts, and after 20 s in vain at one place the robot asks (SV-INC-2026-12-31-02). The hybrid lost 10.7 s in the same case.
2. **The other lost valve is not explained.** `4251/dev_bli_18`, baseline: the rule against pressing acted at 26.6 s, 0.83 m from the true valve; later the robot said "done" wrongly. Before, it turned this valve. One flight each: the rule or chance.
3. **A blind spot.** `3/dev_bli_19`, VLA alone, rule off: 33 s over 8 N and 25 s over 20 N (28.8 N at most), while the sensor at the hand read 0. Worked out from the positions: the robot's **body** touched the pipe (0 mm) and the forearm was 5 mm from a flange; which of the two pressed is not recorded. A sensor at the wrist feels neither, so the rule against pressing would not have acted.
   A second flight of the same version had 1.7 s over 8 N of the same kind (`3/dev_bli_15`). A sensor at the shoulder would not feel the body either.
   With the rule on this did not happen in 20 flights, because the arm stayed in, not because the pressing was felt. Bar 1 measured only the hand and could not see it.

## What this check does and does not show
The repaired rule is **milder**: with an exact map it allows the arm 1.3 m before the valve, where the VLA often puts it out. So bars 1 and 2 were passed by a version that no longer exists. On the 160 recorded flights the repaired rule would not have interrupted any successful grasp (replay, offline),
but whether it still prevents the pressing is **not measured**.
