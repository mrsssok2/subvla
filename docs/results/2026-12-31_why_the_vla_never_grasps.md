# Step 2 after the first exam: why the VLA reaches the valve and never grasps it

2026-12-31. Offline, CPU only, nothing rented. `heldout/` was not opened: valve places in exam flights come from where the baseline turned the valve in the same case (17 places, 2 cm apart at worst between runs).
The first exam was not blind (cases public since 2026-12-26). Position comes from the simulator.

## Root cause
**The model does not see where the valve is relative to its hand. It takes "my arm is out" as proof that the valve is under the hand.** It puts the arm out too early, then believes it has arrived, and stays there until the time is up.

## Evidence
**1. In the demos the arm is out in one place only.** In 175 demos there are 19,839 frames with the arm out. In 0.01 % of them the valve was more than 10 cm from the ideal distance (0.57 m ahead). So "arm out" and "valve under the hand" always came together.

**2. In flight the arm comes out too early, and the robot then stays.** Median [10 % to 90 %]:

| | flights | arm came out | valve ahead at that moment | jaws ever within 5 cm of the valve, seen from above |
|---|---|---|---|---|
| Teacher demos | 102 | 102 | 0.57 m [0.55 to 0.58] | 102 |
| Exam, VLA, camera and sonar | 24 | 22 | 1.25 m [0.97 to 1.33] | **0** |
| Exam, VLA, camera only | 15 | 6 | 1.36 m [1.32 to 1.38] | **0** |

These are the exam flights whose only task was a valve and whose valve place is known; 48 others have no usable place. In the 59 single-valve flights where the arm came out, the robot had not moved forward 20 s later (median -0.10 m).

**3. The test of the cause.** The exam model was asked about 14 recorded moments it was not trained on, with the valve 1.14 m ahead. Then ONE thing was changed: its own arm reading said "out" instead of "in". The pictures stayed the same.

| | arm reading "in" | arm reading "out" |
|---|---|---|
| where the model believes the valve is (true: 1.14 m) | 1.13 m | **0.63 m** |
| speed it wants in the next 3 s (teacher: 0.16 m/s) | 0.08 m/s | **0.01 m/s** |
| arm still out after 10 s | 28 of 28 plans | 28 of 28 plans |

The belief moved nearer in 14 of 14 moments, by about half a metre. With both cameras black: also 14 of 14, so the unchanged hand picture is not the reason.
With the arm "in" it plans to put it out at 0.92 m; the teacher does so at 0.68 m.

It also explains hits: the arm comes down beside or on the pipe instead of over the valve, and the model believes it is in the right place.
And it fits the hybrid: the script takes over at 1.6 m, before the arm comes out.

## What is NOT explained
- Why the arm comes out at 1.25 m in flight, but at 0.92 m in the offline test.
- Why the retrained model hovers about 2 m before the valve and does not fly on.

## This cause was already treated once, without success
The retraining of 2026-12-31 had corrections for exactly this mistake: 4,545 frames in 193 examples with the arm out more than 25 cm from the right place, where the teacher takes it in (100 %).
The mistake itself did become rarer: the arm stayed in for 17 of 20 attempts, and in the other 3 it was folded again. But the model then no longer flew to the valve: **0 of 20**.

## Recommendation for step 3: skip the retraining
The cause is clear, but the retraining aimed at it has been done and failed, and its new fault is not understood. A second one would be a bet: ESTIMATE about 10 % to reach the old bar of 8 of 20, for about 1 dollar more.

Scripts and raw answers (on the laptop, not in git): `results/step2/where.py`, `ask_model.py`, `ask_model2.py`, `corr.py`, `ask_model2.jsonl`.
