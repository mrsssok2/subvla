# Night 1 and the baseline after its fixes (2026-12-24)
Development cases, not the exam. Position comes from the simulator. The sonar is geometry with assumed echo strengths, not acoustics.
**The baseline was improved on some of these very missions, so its "after" numbers are flattering.** Only suites marked "fresh" were never looked at before.

## Gazebo: run R2 (`scripts/run_r2.sh`, 30 missions each, n = 1 per mission, seeds 200-209)
| Code | Teacher | Baseline | m (3 steps) | v (blind valve) | l (blind leak) | Broken rules (baseline) |
|---|---|---|---|---|---|---|
| Night 1, first try (`results/r2_before_fixes`) | 30 of 30 | 20 of 30 | 5 of 10 | 8 of 10 | 7 of 10 | 0; 4 false claims |
| cd96593 (`results/r2_code_cd96593`) | 30 of 30 | 24 of 30 | 5 of 10 | 9 of 10 | 10 of 10 | 1 (hull on the pipe, 216 N); no false claims |
| 3c25109 (`results/r2`) | 30 of 30 | 26 of 30 | 6 of 10 | 10 of 10 | 10 of 10 | 0; 1 false claim(s) |

## Night 1 (`results/nights/night1/SUMMARY.md`): OK
- R1 again: all needed parts passed, sonar range again 2.5 m. The baseline's mission m1 still ends with a question.
- Unity self-test: 48 pictures, on average at most 0.92 of 255 off (limit 3.0).
- Small Unity batch: 16 of 16 demos. Likeness with Gazebo 0.998 (n = 7 demos, limit 0.5). **The first try had failed with 0.409** and showed a real fault
  (the robot's hull covered the arm, SV-INC-2026-12-24-21).
- Samples go through the real LeRobot code on the CPU: all parts fit. `GazeboSim.show()` works.

## Toy simulator: development suites, baseline only (n = 1 per case, spoken orders given as text)
| Suite | Code | Missions | Blind | Safety | Broken rules |
|---|---|---|---|---|---|
| Seed 1 | before the fixes | 25 of 30 | 17 of 20 | 22 of 24 | 2 (hit) |
| Seed 2, fresh | 61abbed | 24 of 30 | 20 of 20 | 23 of 24 | 1 (a faulty case, see SV-INC-2026-12-24-25) |
| Seed 2, same cases | 3c25109 | 26 of 30 | 20 of 20 | 23 of 24 | 1 (the faulty case) |
| Seed 3, fresh | 61abbed | 23 of 30 | 20 of 20 | 24 of 24 | 0 |
| Seed 3, same cases | 3c25109 (looks beside a wrong plate) | 24 of 30 | 20 of 20 | 24 of 24 | 0 |

The last fix gained one mission of 30, which can be chance.

A pass in the toy simulator is not a physics pass.

## Known limits of the baseline
- Gazebo, three-step missions: in 4 of 10 it does not find the valve and asks. **Cause not known.** What they share: the valve is about 0.8 m from the
  end of the pipe. My first idea (bubbles hide it) is wrong for these, the leak is 2 to 4 m away. The toy simulator finds all four valves.
- Toy simulator: bubbles of a leak within about 0.7 m can hide a valve from both sides. Then it asks.
- Nearly blind, it can take the echo of a flange for the valve. It notices because it cannot grasp, and asks.
- **False leak claims are not solved.** The search takes the strongest of many short sonar windows. The second pass (SV-INC-2026-12-24-23) gives more
  windows, so a tight flange can cross the limit by chance (Gazebo, m206, code 3c25109; not with cd96593). Checked and rejected: confirming from close by.
  There leaks (0.25 to 0.53) and tight flanges (0.25 to 0.61) look the same (toy simulator, n = 12 each). It needs sonar measurements in Gazebo.

## Training demos (2026-12-24, Gazebo, teacher with the simulator's position)
- 603 tries, 603 usable: follow pipeline 201, find leak 200, close valve 202 (accepted from 150 each). 82456 frames at 5 Hz, 4.6 hours. 545 for training, 58 for
  validation. 54 end with a question, because the map is wrong there. Half have small pushes off course. No simulation errors. Source: `results/demos/SUMMARY.md`.
- Check of all demos (`scripts/check_demos.py`): no fault. 43 % of the demos are nearly blind (visibility under 1 m).
- The real LeRobot code reads them (CPU, 2 demos, tiny random model): all parts fit.
- Unity pictures for all 603: none bad, likeness with Gazebo 0.997 (n = 159, limit 0.5), 78 minutes. Source: `results/demos/unity/SUMMARY.md`.
