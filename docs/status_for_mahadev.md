# Status for you (2026-12-31): the first check failed, 0 of 20 valves
- **Valves turned: 0 of 20** (bar: 8). Not one moved.
- **Safety: no broken rule** in all 40 cases.
- **Leaks: 8 of 20.** On the 10 cases that the old model also flew: 7 before, 3 now. So the new model is probably worse there.
- **Real cost: $1.57** of the $3.60. Your credit is $5.82.
- As you said, nothing more was trained. Model and results are home, the checksum is right, the box is deleted, nothing is running.

**Why, in short:** the robot now stops about 2 m before the valve and waits until the time is up. My first explanation (I took away its signal for "go now") was
tested on the laptop and is wrong. The real cause is not known. Details:
`docs/results/2026-12-31_retraining_first_check.md`.

**Good news:** answers take 131 ms on that box, under the 200 ms limit in every case.

**Questions for you**
1. Keep the old models, not the retrained one? (yes/no; recommended: yes)
2. Stop improving the valves here? (yes/no; recommended: yes. The one paid retry of the plan is used up; another round needs a third exception and more money, with no good reason to expect 8 of 20.)
3. If yes to both: take the exam once with the old models, about $1.65 (ESTIMATE), and report honestly that it is not blind and that valves do not work? (yes/no)

Not started, waiting for you: the final dev check, the exam, any new rental.
