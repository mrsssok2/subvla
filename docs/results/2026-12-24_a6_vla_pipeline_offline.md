# A6: VLA pipeline and spoken orders, offline checks

2026-12-24. CPU only. **None of this shows skill of a VLA: no model is trained.** Toy simulator, not physics.

| Check | Result | n |
|---|---|---|
| Teacher demos usable, toy simulator (60 seeds per skill) | 180 of 180, 14 of them end with a question | 180 |
| Length of a demo | 134 frames on average (27 s) | 180 |
| VLA pilot plays back recorded labels (a stand-in that knows the recorded path), valves | 8 of 8 closed | 8 |
| The same, all skills, seeds 0 to 3, before the stand-in corrected its heading | 9 of 12; the 3 failures were valves | 12 |
| Spoken orders give the same plan as the text (Piper to Whisper, own sentences) | 12 of 12 (11 of 12 before the fix SV-INC-2026-12-24-17) | 12 |
| Time to understand an order, CPU | median 5.3 s, longest 13.5 s | 12 |
| Toy demos through the real LeRobot 0.4.2 code: convert, noise and missing sensors, loss, save, load, serve | all parts fit; no training step was done | 1 run |

- The playback check says that 5 Hz labels, the 0.2 s delay and the "done" checks are good enough to grip and turn a valve. It says nothing about learning.
- The LeRobot check used a tiny SmolVLA with random weights (`scripts/check_vla_image.py`).
- The sentences are mine, so the speech result says little about other wordings.
