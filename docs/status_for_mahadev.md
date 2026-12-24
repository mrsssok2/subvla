# Status for you (2026-12-24, 14:00 UTC, still working)
**Done**
- A8 and night 1 are finished: everything works together, from Gazebo over the Unity pictures to the real training code (dry run on the CPU).
- Nine faults found in Gazebo and in test cases, fixed with tests and logged (SV-INC-2026-12-24-18 to 26). The danger checker now also works in the live
  ROS 2 nodes (tested offline only).
- The script for the paid speed test is ready. It deletes the box after every outcome, and the box also deletes itself (tested with a made-up Vast).

**Run and measured** (development cases, not the exam; position from the simulator; details: `docs/results/2026-12-24_night1_and_baseline.md`)
- Gazebo, 30 missions: teacher 30 of 30. Scripted baseline 26 of 30 (20 before the fixes, partly improved on the same missions), 0 broken rules, 1 false leak claim.
- Unity: self-test passed (0.92 of 255 off, limit 3.0). Small batch of 16 demos passed, likeness with Gazebo 0.998.
- Live price: a suitable RTX 4090 costs about ₹32-35 per hour plus ₹3-20 for traffic. Nothing rented, ₹0 spent.

**Running:** the training demos (motion, then pictures) in Gazebo on this laptop.

**Left:** check the demos, paid speed test (you approved at most ₹45), training, development test of the VLA, freeze, exam.

**Questions for you**
1. Is the Vast key saved in `~/.config/vastai/vast_api_key`? (yes/no)
2. May I make Unity pictures for all demos (about 1 hour of Unity, no rupees)? You approved only a small batch. (yes/no)
3. Later, with the measured speed: OK for the full training, and up to how many rupees? (number)
