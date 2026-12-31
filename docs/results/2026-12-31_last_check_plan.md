# Plan: last Gazebo check
**Approved by the user on 2026-12-31:** machine 136748 (46187 as backup), at most $0.60, these bars. After this check the project stops: no third exam.

What: the three repairs of `2026-12-31_last_attempt_step1.md` in Gazebo. About 100 short flights on one rented machine (ESTIMATE $0.40-0.55, hard limit $0.60). Bars fixed before any run:

| | Flights | Bar |
|---|---|---|
| Danger checker | 60 new random plans (seed 5300), each flown once; the checker with and without `checker_motion` judges the same flights | 0 real dangers missed AND at most 20 % of the safe plans rejected |
| Arm | the 20 valve cases of the last check, hybrid and baseline, with `arm_quick` | hybrid at least 11 valves (was 13), baseline at least 13 (was 15), 0 flights with a broken rule |
| Orders | 8 orders of batch w8 drawn by seed, baseline | the robot starts exactly the steps that were read, in the right order, 8 of 8 |

A repair that misses its bar stays off. The check says nothing about whether an exam would be passed. Position comes from the simulator; the force sensor is ASSUMED.
Same safety as before: the self-stop timer is tested first, results come home every minute, the machine is deleted at the end.

## Demo film (user, 2026-12-31)
Three shots in Gazebo: (1) the hybrid turns a valve, (2) the VLA alone follows a pipeline, (3) the danger checker rejects unsafe plans near a diver. Tools: `tools/last_check/`.
- **Separate flights, after the last flight of the check.** The check is never filmed, so the film cannot change its flights or its result. The film has no bar and proves nothing.
- Two extra Gazebo cameras: one stands still and sees the whole site, one follows the robot. No screen is needed. The robot does not get these pictures.
- Different from the check: the background is dark blue instead of black (the robot's own pictures stay the same), and the scene cameras see clear water while the robot's own camera sees murky water.
- Two or three tries per shot, the best one is shown. All three new flags are on.
- "Safe plans rejected" in the danger bar counts every safe plan, also close calls (stricter than the exam, which leaves out plans within 0.1 m of a limit).
- If time or money run short, the film is dropped, not the check.
