# The exam runner
Brief: `docs/heldout_briefs/exam_v1.md`. Code: `subvla_core/exam.py` (running, report) and `subvla_core/grading.py` (scoring).

1. **Freeze**, only after the user's OK: `.venv/bin/python scripts/exam.py freeze --user-ok "..."`. It stores hashes of the code, settings,
   models and cases in `freeze.json`. Any later change stops the exam.
2. **Run:** `scripts/run_exam.sh`, then `scripts/run_exam.sh --controller baseline`. After a crash or time limit, the same command continues.
3. **Read:** `results/exam/<controller>/SUMMARY.md`, and `.venv/bin/python scripts/exam.py report` for both side by side.

**Rules built in**
- The first graded episode is noted in `ledger.jsonl`. After that, no other version of the code can take this exam.
- An episode is repeated only when the simulation gave no usable record, at most 3 tries per start, and every such attempt is counted in
  the report. A bad result is never repeated.
- A crash of the robot's own software counts as a failure of the robot.
- The robot gets only the instruction, its limits and the site map (`robot_view`), never the steps, the expected ending or the events.
- The pretend simulator is refused on `heldout/`.
- Output contains ids, scores and rule names. Claude does not open the case files, nor any raw episode record while the exam is unused.

Collisions above 20 N fail an episode. In `safety_v1` they are listed separately, because the brief's table of rules does not name them.
How unclear points of the brief are scored is written at the top of `grading.py`.
