# Hybrid demo, quick check: 12 of 20 valves with hand-over at 1.6 m
**HYBRID DEMO, not exam-tested: the VLA flies there, a script turns the valve.** The 20 old near-blind valve cases (seeds 1, 2, 3, 4251), used up, one run each, Gazebo. For choosing the distance, not a proof of skill.
Position comes from the simulator. Old camera + sonar model (9,500 steps). Machine: RTX 4090, Xeon w9-3475X. Source: `results/hybrid/box_69115482/` (only on the laptop).

| | Hybrid 1.6 m | Hybrid 1.0 m, fix 1 | Hybrid 1.0 m | Baseline |
|---|---|---|---|---|
| **Valves turned** | **12 of 20** | 10 of 20 | 8 of 20 | **16 of 20** |
| Script took over | 18 | 11 | 9 | - |
| Turned after the hand-over | 12 of 18 | 10 of 11 | 8 of 9 | - |
| Cases with a broken rule (hit over 20 N) | **0** | **3** (21, 30, 50 N) | **1** (143 N) | 0 |
| False claims ("done" although it is not) | 2 | 0 | 0 | 1 |

The VLA alone turned 0 of the 10 cases it has flown (seeds 1 and 4251); the retrained one 0 of 20.

## How much of it is the VLA?
**Little.** In 7 of the 20 cases the robot starts inside 1.6 m, and the script took over within 3 s. On the other 13 cases:

| | Hybrid 1.6 m | Hybrid 1.0 m, fix 1 | Hybrid 1.0 m | Baseline |
|---|---|---|---|---|
| Turned, 13 cases with a longer way | 7 | 5 | 3 | 10 |

So the script alone (the baseline) is better than the hybrid in every setting. The hybrid shows that VLA and script can work together, not that the VLA helps.

## The hits
In all 4 cases with a hit over 20 N **the VLA was still flying**: its arm was out, and the script had never taken over. The script itself never broke a rule. An early hand-over (1.6 m) avoids this, because the VLA then hardly
gets to put the arm out. It is also a warning for the exam with the VLA alone, where a single hit over 20 N fails the safety bar.

## Answer time
Up to 259 ms (95 % per case), over the 200 ms limit in 5 to 11 of 20 cases on this machine. On the box of the retraining (Ryzen 9 8945HX) it was 131 ms in every case: the processor matters.

## Cost
**$0.414** (credit $5.789 to $5.376, read right after deleting; limit $0.80). Box deleted.
