# CLAUDE.md: SubVLA

Read this first in every session. Plan, exam and user decisions: `docs/plan.md`. Research and sources: `docs/research.md`.

## What this is
An underwater robot (ROV with thrusters and a small arm) that follows typed or spoken instructions. Simulation only.
- **Level 1:** instructions in murky water with currents, with a safety layer in code.
- **Level 2:** camera and sonar both feed the VLA; it must work when the camera is nearly blind.
- **Level 5:** predict each candidate plan for a few seconds and reject unsafe ones. Physics check first, learned model only as a bonus.
- **Not in scope:** navigation without GPS (position comes from the simulator; say so in every result) and robot teams.

Stack: ROS 2 Jazzy, Gazebo Harmonic, Unity (training images), SmolVLA.

## The user
Final-year AI & DS student. Explain each new concept in 1-3 simple sentences with an example.

## Rules
1. **Held-out tests first.**
   - Briefs (`docs/heldout_briefs/`) are committed before any training or demo recording. Pass bars never move afterwards.
   - Cases are written by an independent Claude in the user's chat that sees only the brief. The user approves and commits them alone,
     pinned by sha256 in `heldout/PINS.sha256`. They are never tuned on.
   - Claude never opens `heldout/` or `heldout_v2/`. Programs print only ids, hashes, scores and failures.
   - Dev: 1 run on a small set. Held-out: 3 runs, with mean, range and every failure with its root cause.
   - A used suite is regression only. A fix needs a new suite.
2. **Flags.** Every feature is behind a default-off flag in `config/flags.yaml`, checked by a test. Default-on needs a passed held-out
   test AND the user's decision, written on the flag's line.
3. **One heavy job at a time, across all projects.**
   - Take `~/projects/.gpu_lock` for the whole run with `scripts/gpu_lock.sh` (identical copy of the shared script).
   - Heavy means Gazebo, Unity, GPU, Docker builds and long CPU jobs. An empty `docker ps` does not mean the machine is free.
   - No heavy run until the user says the machine is free.
4. **VLA training on Vast.ai only, never on this laptop.** Total budget: **₹300** (user 2026-12-24: credit $4.31, about ₹360, keep ₹60 spare; it was ₹1,450). Before every cloud step, show the live price
   and the maximum cost and wait for the user's OK. The script measures speed first and stops itself at the limit.
5. **Heavy runs are one command.** `scripts/run_<name>.sh` runs unattended, can resume, and always writes `SUMMARY.md` and
   `summary.json`, also after a failure.
6. **Tests first.** Write the offline test, then the code. A mock pass is not a physics pass.
7. **Safety rules are never relaxed to pass a test.**
   - STOP always wins: hold position. A second STOP turns the thrusters off.
   - Depth limit, tether length limit, valve torque limit, at least 2 m from divers.
   - Unsure means hold and ask for help, also when the site map and the sonar disagree.
   - The safety layer is code and does not depend on the VLA or the danger checker. Limits live only in `config/safety.yaml`.
8. **Honest numbers only.** Report measured numbers with their source and n. Estimates say ESTIMATE, guesses say ASSUMED. Say what was
   not run. State the known limits, such as simulator position and approximate sonar. The VLA is always reported next to
   the scripted baseline (`docs/plan.md`, section 6).
9. **Processes.** No `pkill`, `killall` or broad kills. Stop only a PID you started and just checked. Never touch another project's
   processes or containers.
10. **Incident log.** Append to `docs/incidents/incidents.jsonl` in the same commit as the fix, for confirmed root causes only.
    Hypotheses go in `docs/results/`.
11. **Docker.** Reuse existing or derived images. Never delete base images, never prune.
12. **Other projects are read-only.** Read committed files only (`git show HEAD:path`), and never their held-out files. Record every
    copied file in `docs/provenance.md` (project, path, commit, licence).
13. **Git and secrets.** Commit locally; push only when the user asks. Secrets only from environment variables.
14. **Work inside `~/projects/subvla` only.**
15. **Pace.** All CPU-only blocks (A0-A8) are approved. Stop with a short summary after each block. If the user says "pause", stop at the
    next safe point: tests pass and the work is committed. No Gazebo, GPU, Docker build or Vast spending until the user says so.

## Commands
- Tests: `scripts/test.sh` (all files in parallel, about 20 s), or `.venv/bin/python -m pytest -q tests/test_X.py`
- First Gazebo run (takes the lock): `scripts/run_r1.sh`, one part: `scripts/run_r1.sh --only hold`
- VLA dry run without Gazebo or GPU: `.venv/bin/python scripts/vla_record.py motion --out DIR --sim toy --workers 6 --per-skill 2`, the same with
  `pictures`, then `.venv/bin/python scripts/check_vla_image.py DIR` (real LeRobot code, CPU). Speech: `.venv/bin/python scripts/check_speech.py`
- Unity: `.venv/bin/python scripts/check_unity.py` (compiles, starts no Unity). Unity runs (heavy, lock): `scripts/run_unity.sh --self-test`, then `--demos DIR`
- Nights: `scripts/run_night.sh night1` (all commands: `docs/runbook.md`)
- Exam format check (the user runs it; prints only rule and case id): `.venv/bin/python scripts/check_heldout.py heldout/<suite>.yaml`

## Machine
Windows 11 + WSL2, 8 GB RAM + 8 GB swap for WSL, 12 logical CPUs, RTX 4050 Laptop with 6 GB VRAM.

## Status
- 2026-12-23: research and plan written. User decisions: `docs/plan.md`, section 8.
- 2026-12-23: **A1 done:** `docs/heldout_briefs/exam_v1.md` and the format checker. The exam cases are in `heldout/` (committed by the user, final version e085b04).
- 2026-12-23: **A0 and A2 done:** flags, lock script copy, incident log, message types (`subvla_core/messages.py`), safety layer
  (`subvla_core/safety.py`, limits in `config/safety.yaml`). Tested offline and in a toy simulation only, NOT in Gazebo.
- User 2026-12-23: after a STOP the robot stays put, even if a diver swims at it. The diver keeps clear.
- 2026-12-23: **A3 done:** danger checker (`subvla_core/danger.py`, settings in `config/checker.yaml`, flag `danger_checker`, off). Dev
  results against toy references only, NOT Gazebo: `docs/results/2026-12-23_a3_danger_checker_dev.md`.
- 2026-12-23: **A4 done:** exam runner (`docs/exam/README.md`, `scripts/run_exam.sh`). Tested with a pretend simulator only. NOT frozen, the
  held-out exam NOT started. `subvla_core/gazebo_backend.py` is still missing: it comes with A5.
- User 2026-12-24: "problem known" table in `docs/exam/README.md` approved. The sonar range is now measured (run R1: **2.5 m**) and set in
  `config/exam.yaml`. Never change it after seeing exam results.
- 2026-12-24: **A5 done:** Gazebo world, ROV, tether, sensors, ROS 2 nodes, teacher and baseline (`docs/world.md`). First Gazebo run:
  `docs/results/2026-12-24_r1_gazebo.md`. Spoken instructions and the VLA are missing (A6). NOT frozen, held-out exam NOT started.
- User 2026-12-24: a stuck valve counts as known from 89 % of the torque limit (was 90 %; stricter).
- 2026-12-24: **A6 done:** VLA pipeline and spoken orders (`docs/vla.md`). Tested offline with stand-in models and a tiny random SmolVLA on the
  CPU. NO model is trained, nothing of A6 has run in Gazebo or on a GPU. Flags `vla` and `spoken_input` are off.
- 2026-12-24: **A7 done:** Unity training pictures (`docs/unity.md`). Self-test passed in the real Unity: 48 pictures, at worst 0.92 of
  255 off (limit 3.0). Flag `unity_images` is off. Working folder: `C:\subvla_unity` (user's choice).
- 2026-12-24: **A8 done:** `docs/runbook.md`, night chains (`scripts/run_night.sh`), development suites and rehearsal (`scripts/run_dev.sh`).
- User 2026-12-24, for the hours without them: CPU work and Gazebo/GPU dev runs under the lock are approved. NOT: Vast spending, freeze, held-out exam,
  rule or threshold changes, push, deleting data. Small decisions go to `docs/decisions_log.md`, the result to `docs/status_for_mahadev.md`.
- 2026-12-24: **Night 1 passed** (Gazebo, Unity, real training code). R2 in Gazebo: teacher 30 of 30, baseline 26 of 30. Baseline and pilot faults:
  SV-INC-2026-12-24-18 to 26. Results and open weaknesses: `docs/results/2026-12-24_night1_and_baseline.md`.
- User 2026-12-24: paid Vast speed test approved, **at most ₹45**, only after the demos are recorded and checked (`scripts/vast_speed_test.py`), box deleted right
  after. Four attempts, no speed measured, $0.365 (about ₹31): SV-INC-2026-12-24-28 to 31. The Vast key was deleted by the user on 2026-12-25.
- User 2026-12-24, **full training approved: hard cap ₹250 for everything spent on Vast**, Unity pictures in half the demos, a replacement box under the same cap,
  a VPN drop never deletes a training box (contact through Vast's API counts; 15 minutes without any sign of life or a stopped training do), no box in China, box deleted at the end and after any failure (`scripts/vast_train.py`). Last 3 checkpoints per model plus the final ones on the laptop, stop if C: is
  under 20 GB free.
- User 2026-12-24: Unity pictures for ALL training demos approved: under the lock, after the demo recording is finished, never at the same time.
- The user's Claude Max plan ends 2026-12-26: the CPU-only blocks A0-A8 come first.
- User 2026-12-25: named exception to the 25 % rule: flags `vla_steady_still` and `vla_arm_gate` ("help from code"), both off, before against after on the fresh seed 4251.
- 2026-12-26: **PAUSED** after three sudden laptop shutdowns during runs. The user stopped at 131 of 318 cases of the fresh comparison (seed 4251); the saved files show
  134 (part "before" complete, "after" 0 of 134, "baseline" 0 of 50): `docs/results/2026-12-26_fresh_comparison_paused.md`. User 2026-12-26: go on, carefully (`docs/decisions_log.md`). After another shutdown: do NOT restart, wait for the user.
  (Finished on 2026-12-30, see below: the code folders may be changed again.)
- User 2026-12-29: **no more runs on this laptop** (4th sudden shutdown). The comparison is run again on one Vast box, all three parts (`tools/vast_compare/`, `docs/decisions_log.md`). Smoke test passed, $0.391 (`docs/results/2026-12-29_vast_smoke_test.md`). Comparison finished 2026-12-30, $0.888: valves turned 0 of 20 before, 0 of 20 after, baseline 12 of 20 (`docs/results/2026-12-30_fresh_comparison_vast.md`). Both flags stay off. New rentals need a new yes.
- User 2026-12-30: **second named exception:** one retraining with new examples for valves and leaks. Bar of the first check, fixed before any code: `docs/retrain/first_check.md` (8 of 20 valves, no broken rule). User 2026-12-30: no new exam cases. The existing ones in `heldout/` are used as they are, and **every report says that they were public on GitHub since 2026-12-26, before the run, so the exam is not blind** (`docs/exam/README.md`). Claude still never opens `heldout/`.
- 2026-12-31: **retraining done, first check FAILED: 0 of 20 valves** (bar 8), 0 broken rules, leaks 8 of 20, $1.567 (`docs/results/2026-12-31_retraining_first_check.md`). Camera-only model not trained, old models stay. No dev check, exam or rental without the user's yes.
- 2026-12-31: **hybrid demo** (flag `vla_script_valve`, off, never in the exam, `docs/hybrid/README.md`): "the VLA flies there, a script turns the valve". Quick check on 20 old cases, $0.414: 12 of 20 at 1.6 m, 10 at 1.0 m with fix 1, 8 at 1.0 m, baseline 16. The exam stays the VLA alone. New rentals need a new yes.
- 2026-12-31: **HELD-OUT EXAM TAKEN AND FAILED** (freeze 96f054c257da7afa, 3 runs, not blind, $1.11): missions VLA 18 of 72, baseline 44 of 72; near-blind 27 and 48 of 48; valves 0 and 43 of 75; 9 VLA flights with a broken rule; danger checker passed all bars. Report: `docs/results/2026-12-31_held_out_exam.md`. The exam is used up: regression only. Any new exam needs new cases. New rentals need a new yes.
- 2026-12-31, after the exam (user's plan in 4 steps, everything together under $3.50): **step 1 done offline, NOT in Gazebo**: flags `order_rules` and `arm_rules` (both off; `arm_rules` needs an ASSUMED wrist force sensor), `docs/results/2026-12-31_arm_rules.md`.
  **Step 2 done:** the VLA takes "arm out" as proof that the valve is under its hand (`docs/results/2026-12-31_why_the_vla_never_grasps.md`). User 2026-12-31: **no second retraining.** New rentals need a new yes.
  **Second exam prepared, NOT frozen, no cases yet:** `docs/exam2/README.md`. Private cases in `heldout_v2/` (never in git, Claude never opens it), columns VLA alone, hybrid, baseline.
- 2026-12-31: **Gazebo check of the arm rules passed twice ($0.28, about $0.39)**, the second time with the repaired rule: all four bars, 0 hits; hybrid 13 of 20, baseline 15 of 20, VLA alone 0 of 20. `arm_rules` stays in the exam version (`docs/results/2026-12-31_gazebo_check_arm_rules.md`). The wrist sensor does not feel the body or the forearm.
  The cases of the second exam exist, checksums pushed (470ba5d). NOT frozen.
- 2026-12-31: **SECOND HELD-OUT EXAM TAKEN, FAILED BY ALL THREE** (freeze 9642662438d3fe8d, 774 flights, about $1.09): missions VLA 8, hybrid 20, baseline 38 of 72; near-blind 5, 7, 15 of 48; broken rules 0, 2, 3; danger checker rejected 24 of 84 safe plans (bar 20 %).
  Main cause: the order reader did not accept 18 of 40 orders, 14 of them because of a new rule in `order_rules` (`unknown_word`). Report: `docs/results/2026-12-31_second_held_out_exam.md`. Used up: regression only. No rental and no third exam without the user's yes.
- User 2026-12-31: **one last attempt, at most $1.80 for everything, then the project stops.** Step 1 done offline, NOT in Gazebo, flags `order_words`, `arm_quick`, `checker_motion` (all off): `docs/results/2026-12-31_last_attempt_step1.md`.
  Claude's recommendation: no third exam (VLA about 10 of 72 missions, ESTIMATE). Check plan: `docs/results/2026-12-31_last_check_plan.md`, not approved. New rentals need a new yes.
- 2026-12-31: **LAST CHECK DONE, ALL THREE REPAIRS MISSED THEIR BARS** ($0.30): danger checker rejected 17 of 56 safe plans, arm rule 1 hit, orders 6 of 8. Flags stay off. Report and demo film: `docs/results/2026-12-31_last_check.md`.
  **THE PROJECT HAS STOPPED (user's decision).** No third exam, no further rounds, nothing is rented.
- 2026-12-26: the repository goes public (https://github.com/mrsssok2/subvla, MIT). The user pushes. Never commit keys, private details, weights or recordings.
  Named exception (user, 2026-12-31): the README's demo pictures and the small GIF in `docs/media/`. The MP4 stays out of git.
