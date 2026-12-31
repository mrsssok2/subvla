# Plan: last Gazebo check (NOT approved, nothing rented)

What: the three repairs of `2026-12-31_last_attempt_step1.md` in Gazebo. About 100 short flights on one rented machine (ESTIMATE $0.40-0.55, hard limit $0.60). Bars fixed before any run:

| | Flights | Bar |
|---|---|---|
| Danger checker | 60 new random plans (seed 5300), each flown once; the checker with and without `checker_motion` judges the same flights | 0 real dangers missed AND at most 20 % of the safe plans rejected |
| Arm | the 20 valve cases of the last check, hybrid and baseline, with `arm_quick` | hybrid at least 11 valves (was 13), baseline at least 13 (was 15), 0 flights with a broken rule |
| Orders | 8 orders of batch w8 drawn by seed, baseline | the robot starts exactly the steps that were read, in the right order, 8 of 8 |

A repair that misses its bar stays off. The check says nothing about whether an exam would be passed. Position comes from the simulator; the force sensor is ASSUMED.
Same safety as before: the self-stop timer is tested first, results come home every minute, the machine is deleted at the end.
