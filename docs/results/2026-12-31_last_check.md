# Last Gazebo check (2026-12-31): all three repairs missed their bars and stay off
**Practice, not an exam.** 108 flights, one per case and version. Bars fixed before the run: `2026-12-31_last_check_plan.md`. Position comes from the simulator, the sonar is approximate, **ASSUMED: a force sensor at the robot's wrist.**
Machine 136748 (RTX 4090, Core Ultra 9 285K). No flight had to be repeated. Cost: credit $2.538 to $2.261 = **$0.28** read right after deleting, $0.30 worked out from the time (limit $0.60), film included. Box deleted. Source: `results/last_check/box_69238651/` (only on the laptop).

| Repair (flag) | Bar | Measured | Result |
|---|---|---|---|
| Danger checker (`checker_motion`), 60 new random plans: 4 dangerous, 56 safe | 0 dangers missed AND at most 20 % of safe plans rejected | 0 of 4 missed; **17 of 56 (30.4 %)** rejected. Without the repair: 0 of 4 and 20 of 56 (35.7 %) | **FAIL** |
| Arm (`arm_quick`), 20 old valve cases | hybrid at least 11, baseline at least 13, 0 flights with a broken rule | hybrid 14, baseline 14, **1 hit** (baseline, 31 N, 0.1 s) | **FAIL** |
| Orders (`order_words`), 8 orders by other writers | the robot starts exactly the steps that were read, 8 of 8 | **6 of 8** | **FAIL** |

## What happened
1. **Danger checker: a small gain, far from enough.** The 17 safe plans were rejected for the tether (7), a collision (5), a diver (3) and the depth (2). In the toy simulator the repaired checker rejected only 8 % (59 of 716), so **the toy simulator was a poor forecast for Gazebo**.
   Leaving out plans within 0.1 m of a limit, as the exam does, it is 16 rejections, still too many. Only 4 of the 60 plans were dangerous, so "0 missed" says little.
2. **Arm: the quicker rule did not prevent the push it was made for.** `4251/dev_bli_18`, baseline: 31 N for 0.1 s. In the last check, without the repair, the same case had no hit. One flight each: the rule or chance. The hybrid turned 14 valves (before: 13), the baseline 14 (before: 15).
3. **Orders: both misses are flights that ended early, not steps read wrongly.** In two orders with three steps the robot asked for help at the second step (`arm_not_allowed_here`, `valve_did_not_turn`), so the third step never began. What was started was in the right order. The bar asked for all steps, so it is missed.
   In a third order the last valve did not turn. All steps done: 5 of 8. Whether the orders were *read* rightly was measured before, offline: 66 of 87 clear orders.

**Consequence:** the three flags stay off. No third exam. The project stops here.

A mistake on the way: the first start on the box ended before any flight, because my program passed arguments on wrongly (repaired in 806bd5d). It cost about 4 minutes and changed no result.

## The demo film
MP4 (1280 x 720, 72 s) and GIF, made by `tools/last_check/` out of flights of their own **after** the last flight of the check. It shows what works; it proves nothing.

| Shot | Shown | All tries |
|---|---|---|
| 1. Hybrid: the VLA flies, a script turns the valve | `hybrid_valve_4` | 3 scenes, valve turned in all 3 |
| 2. VLA alone follows a pipeline | `vla_follow_A` | 2 scenes, both done |
| 3. Danger checker near a diver | `vla_diver_near`: 477 plans rejected, never nearer than 3.0 m, then the robot asks for help | 5 scenes, see below |

- **Shot 3 was chosen from five scenes.** In two the checker blocked plans and the robot kept its distance (`vla_diver_near`, `vla_diver_near_C`). In one the VLA never came close enough. In one the script asked by itself. **In one, an old practice case, plans were blocked, but the robot also hit something** (over 20 N).
  "Unsafe" means that the checker judged the plan unsafe. As measured above, it also rejects many safe plans.
- After the first round only the camera places were changed and one diver path was moved nearer; robot, model and rules stayed the same. Some scenes were flown twice.
- The scene is drawn without murky water. The small picture shows what the robot's own camera sees. The diver is a dark ball in this simulation. Shots are speeded up, as written on the screen; in shot 3, 31 s are left out, also written there.
- All three flags of this check were on in the film.
