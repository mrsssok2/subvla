# Gazebo check of the arm rules, before the second exam
**Written before the run; the bars do not move afterwards.** Practice cases, used up, NOT an exam. Position comes from the simulator. ASSUMED: a force sensor at the robot's wrist. Bars and case choice: Claude's proposal of 2026-12-31, valid with the user's yes to the rental.

**Why:** the flag `arm_rules` has never met real physics. Two questions: does it stop the pressing, and does it leave good grasps alone?

**Cases:** the 20 old near-blind valve cases (`docs/retrain/first_check_cases.json`), one flight each in four versions, 80 flights. All four versions of a case are flown before the next case.

| Version | Arm rules | Compared with |
|---|---|---|
| VLA alone, without | off | |
| VLA alone, with | on | the version without, same cases, same run |
| Hybrid 1.6 m, with | on | 12 of 20 on 2026-12-31 without |
| Baseline, with | on | 16 of 20 on 2026-12-31 without |

**Bars**
1. **No lasting pressure:** with the rules, no flight has more than 8 N at the hand for longer than 1.0 s without a break, and none more than 20 N for longer than 0.5 s. (The rule acts after 0.3 s, or at once above 20 N; the rest is time to let go.)
2. **Not more hits:** with the rules, the VLA alone has at most as many flights with a hit over 20 N as without. And if the version without never presses over 8 N, bar 1 is "NOT SHOWN" for it, not passed.
3. **Good grasps stay:** hybrid at least 10 of 20, baseline at least 14 of 20. Two fewer than before is allowed, because the same case can end differently from one flight to the next (ASSUMED size).
4. **No hit over 20 N in the hybrid and the baseline** (before: 0 in both).

**What follows**
- All bars passed: `arm_rules` stays in the exam version.
- One bar missed: the rule is repaired or leaves the exam, before the freeze. A second check would need a new yes.
- Every flight in which the rule acted during a script's grasp is looked at, also when the bars are passed.

**Not covered:** single sudden blows cannot be prevented by rule 1, only counted here. The order rules are not tested in Gazebo, because they are pure text: they read all 160 clear practice orders of the four old suites correctly, all 23 clear orders as speech recognition really heard them, and asked at all 12 unclear ones (2026-12-31, offline; the old rules did the same).

**Seen before the check, in the simple simulator (not a physics pass):** the baseline flew all 20 cases with the rules on. 16 were turned. In 19 cases the rule never acted. In `4251/dev_bli_18` it did: the robot had failed at the valve and reached for a place 0.86 m from the
valve on the map; without the rule it failed as well. In 63 successful script flights in Gazebo that distance was never above 0.70 m, so the limit of 0.75 m stays. The baseline then tried the same place again until the time was up, without asking.

## Repeat with the repaired rule
**Written before the run.** User, 2026-12-31: yes, machine 160124 or 59068, at most $0.60. Reason: the first check passed all bars, but with a rule that had a mistake (`docs/results/2026-12-31_gazebo_check_arm_rules.md`). Same 80 flights, **same four bars**.
Also reported, without a bar: the longest pressure of any part of the robot, because the sensor at the wrist does not feel the body and the forearm. If a bar is missed, `arm_rules` leaves the exam. There is no third check.
