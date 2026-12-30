# New held-out cases (v2)
**Why:** the cases in `heldout/` (v1) became public with the push of 2026-12-26. They were never run, trained or tuned on, but nobody can prove any more that a model or its makers did not see them.
User, 2026-12-30: new cases by an independent author, committed before any run. **v1 is retired for the exam.** It may serve as a public example, never as proof.

**What stays:** the brief `docs/heldout_briefs/exam_v1.md`, with its rules, numbers of cases and pass bars. No bar changes. Only the cases are new.

**Order**
1. The user opens a new chat with an independent Claude that has no access to this repository, and gives it ONLY the brief and this sentence: "Write new cases. Do not look for or use any existing cases of this project."
2. The user saves the four files in `heldout_v2/` on the laptop. This folder is in `.gitignore`: **the cases do not go to GitHub before the exam is over.**
3. The user runs the format checker and the reach checker (`scripts/check_heldout.py`, `scripts/check_heldout_reach.py`). They print only rule names and case ids. Faults go back to the author, not to Claude in this project.
4. The user writes `docs/exam/PINS_V2.sha256` (`sha256sum heldout_v2/*.yaml`) and commits and pushes it **before the retrained model flies its first case**. So everyone can check later that the cases are older than the result, without reading them.
5. The user keeps a second copy of `heldout_v2/` outside this laptop (it shuts down suddenly).
6. After the exam the four files are published, and anyone can compare them with the pins.

**Claude never opens `heldout_v2/`,** as with `heldout/`. Programs print ids, hashes, scores and failures only.

**Still to build before the freeze (no money):** the exam runner reads `heldout/` and its pins; it must take `heldout_v2/` and `PINS_V2.sha256`. On a rented box the cases are uploaded by the user's command, and deleted with the box.
**Still open for the user:** how a case counts that cannot be graded, like `dev_saf_16` (proposal: as failed, the strict way). To be decided before the freeze.
