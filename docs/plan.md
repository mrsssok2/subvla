# SubVLA plan

Status 2026-12-24: **approved by the user; blocks A0 to A8 done.** Research and sources: `docs/research.md`.
All times and costs are ESTIMATES. Pass bars were set on 2026-12-23, before any training.

## 1. Scope
- **Level 1:** an ROV with thrusters and a small arm follows typed or spoken instructions ("follow pipeline B, find the leaking
  flange, close valve 3") in murky water with currents. A safety layer in code can always overrule the model.
- **Level 2:** camera and sonar both feed the VLA. It must still work when the camera is nearly blind.
- **Level 5:** before acting, predict the next few seconds of each candidate plan and reject unsafe ones. Physics check first;
  a learned world model only as a bonus.
- **Not in scope:** navigation without GPS, and robot teams. Position comes from the simulator, and every result says so.

## 2. How it works
1. **Instruction:** speech becomes text; code splits it into short steps and checks that each target exists.
2. **VLA (SmolVLA; details in `docs/vla.md`):** sees the front camera, arm camera, sonar image, robot state and the current step. It proposes several
   short plans: velocities plus arm motion.
3. **Danger checker (Level 5):** simulates each plan for 3-5 s and rejects unsafe ones. It runs once per new set of plans, not at every
   10 Hz tick (about 0.2 s for 8 plans). None left: hold position and ask.
4. **Safety layer:** last check on every command. It does not depend on the VLA or on the checker.
5. **Controller:** turns velocities into thruster forces and holds against the current.

**Safety rules** (numbers only in `config/safety.yaml`):
- STOP always wins, from any state, over every other command.
- Depth limit and tether length limit.
- At least 2 m between a diver and any part of the ROV or arm.
- Valve torque limit of the arm.
- Unsure means hold and ask: target not found, two possible targets, map and sonar disagree, stale sensor data, or no safe plan.
- Diver positions come from the simulator, as if each diver wore a tracking beacon. The robot does not have to spot divers itself.
- The arm's wrist limit is 0.6 N·m (maker's page). Simulated valves must turn with less than that, except the `stuck` ones.
- First STOP: hold position. Second STOP: thrusters off. Only the user can end a STOP.

## 3. Build order
Your Claude Max plan ends on 26 December, so work needing the most reasoning and code comes first. Phase A is CPU only, with tests
written first. Approved once for all blocks; I stop with a short summary after each one. If you say "pause", I stop at the next safe
point: tests pass and the work is committed. Phase B needs little Claude time because each heavy run is one command.

### Phase A: 24 to 26 December, no Gazebo, no GPU
"Claude time" is my working time. It excludes your reviews and the author's work.

| # | Block | Done when | Claude time |
|---|---|---|---|
| A0 | Repo skeleton: flags, lock script copy, incident log, message formats, test setup | Tests prove flags are off and the lock script matches the shared copy | 10-15 min |
| A1 | **Exam briefs** and format checker (done 2026-12-23) | Committed; you approve; the author can start | 15-25 min |
| A2 | **Safety layer** | Each rule tested at, just under and just over its limit; STOP wins in every state | 20-30 min |
| A3 | **Level 5 danger checker**: ROV motion, tether, moving diver, pipes | Hand-made safe and unsafe plans sorted correctly; time for 8 plans measured on the CPU | 30-45 min |
| A4 | **Exam runner**: hash check, freeze, 3 runs, resume, grading, report | A full fake exam passes; wrong hash, crash and restart all handled | 25-40 min |
| A5 | **World, ROV, ROS 2 nodes**: pipes, flanges, leak, valves, divers, current, sonar, tether link, scripted teacher, **scripted baseline** (section 6) | Files parse; node logic passes against a fake simulator. **Not a physics result** | 45-75 min |
| A6 | **VLA pipeline**: recorder, converter, training script, inference server, sensor dropout | Tiny fake dataset passes through every step that needs no GPU; NaN and shape checks | 40-60 min |
| A7 | **Unity C# scripts**: replay recorded paths, water shader, caustics, image export | **Done 2026-12-24** (`docs/unity.md`): C# compiles, formulas match Python. Unity itself not started yet | 30-45 min |
| A8 | **One-command runs** (section 4) and `docs/runbook.md` | **Done 2026-12-24** (`docs/runbook.md`): chains, rehearsal and all run scripts pass with stand-ins, including failure, time limit and restart | 20-30 min |

Total about **4 to 6 hours of Claude time**. If time runs out, A7 is cut first: the project can train on Gazebo images alone.

### Phase B: heavy runs, only after you say the machine is free
Target: **5 laptop nights at most** (a night is about 8 h). If a night fails, the baseline moves to a free daytime slot. Cloud work runs during the day.

| Order | Where | What runs | Accepted when | Time |
|---|---|---|---|---|
| **Night 1** | Laptop | R1 smoke test, R2 scripted expert on dev missions, 10 sample recordings turned into images | ROV holds within 0.3 m in a 0.3 m/s current; arm turns a valve; expert at least 80 % with 0 safety violations; samples pass the format check; RAM, VRAM and speed recorded | 5-8 h |
| **Day, cloud C1** | Vast, many CPU cores | R3 record about 600 demonstrations (200 per skill), about 10 worlds in parallel, motion only | At least 450 pass the simulator's own success check | 3-4.5 h |
| **Night 2** | Laptop | R4 images: replay the recorded motion in Gazebo (camera and sonar), then in Unity | Every frame matches its recorded pose; a sample sheet for you to look at | 6-8 h |
| **Day, cloud C2-C4** | Vast GPU | R5 pilot, then main and camera-only models | Loss falls, no NaN, cost below your approved limit | 12-18 h; about 1 day if C3 and C4 run on two boxes |
| **Night 3** | Laptop | R6 dev test with VLA, checker and safety on, plus a timed exam rehearsal on dev cases | At least 10 Hz; 0 safety violations; projected exam time at most 8 h; then you approve the freeze | 4-6 h |
| **Night 4** | Laptop | R7 **held-out exam, all 3 runs** | Section 5 | about 7-8 h |
| **Night 5** | Laptop | Scripted baseline on the exam (section 6), or repeat a failed night | | about 5.3 h |

**Why demos go to the cloud.** On the laptop, 600 episodes take 14-30 h, or 2-4 nights. That uses 81 s per episode (measured in gurdy4: 240
episodes in 5 h 25 min) up to 180 s (ASSUMED). Ten parallel worlds need 1.5-3 h plus about 1.5 h of setup. Ten worlds on a box with
about 32 CPU threads is ASSUMED; the script measures it first and picks the number.

**Why motion only.** Cameras and GPU lidar need a graphics card. Without one, Gazebo uses slow
[software rendering](https://gazebosim.org/api/sim/8/headless_rendering.html). So C1 saves every pose (ROV, arm, tether, divers, valves,
leak), and Night 2 makes the images by teleporting to those poses.

### Cloud cost, all ESTIMATES
**Out of date since 2026-12-24:** the budget is now ₹300 in total (section 8, item 12). The table below no longer fits it.

Price used: ₹44/h, the median RTX 4090 price on Vast (sources in `docs/research.md`, section 10).

| Step | Hours | Cost |
|---|---|---|
| C1 demo recording | 3-4.5 | ₹130-200 |
| C2 pilot training | 1.5 | ₹65 |
| C3 main model, camera + sonar | 5-8 | ₹220-350 |
| C4 camera-only model | 5-8 | ₹220-350 |
| Storage and transfer | | ₹100 (ASSUMED) |
| **Total** | | **about ₹735-1,065** |
| One training retry, only if needed | 5-8 | ₹220-350 |

- I found **no reliable price for a Vast box without a GPU**, so C1 uses the GPU box price. A CPU-only box may be cheaper.
- If only a GPU box is available for C1, it can also make the Gazebo images in the same rental, which shortens Night 2.
- **No spending without your OK, each time.** Before every cloud step I show the live price, the hours and the most it can cost in
  rupees, and wait. The total budget (question 5) is a ceiling of ₹1,450, not a permission.
- The cloud is used only when it saves laptop nights. If Night 1 shows the demos fit in one laptop night, C1 is dropped.

**Bonus, only after R7:** a learned world model, kept only if it beats the physics check on a new held-out set.

## 4. One command per heavy run
Each run is `scripts/run_<name>.sh`. Every one of them:
- checks the lock, free RAM, disk and files first, and refuses to start with a clear reason;
- holds `~/projects/.gpu_lock` for the whole run (laptop runs);
- has a time limit per episode and in total, and continues where it stopped if started again;
- stops only processes it started itself;
- always writes `results/<run>/SUMMARY.md` and `summary.json`, also after a failure: pass or fail, numbers with n, failures, what
  did not run, and the next command.

**Overnight scripts** chain several steps, for example `scripts/run_night1.sh`. A failure must not waste the rest of the night:
- Each step writes to its own new folder and never changes the output of an earlier step.
- Output is checked, hashed and only then marked `DONE`. A later step reads only `DONE` input.
- If a step fails, steps that depend on it are skipped with the reason, and independent steps still run.
- Finished episodes are saved one by one, so a crash loses at most the current one.

**Saving simulator time:**
- No window; cameras and sonar are on only when the test needs them.
- Teleport to the start position when the approach is not what is tested. Example: a diver-distance test starts 4 m from the diver.
- Never teleport during the part being tested, and every result says where teleport was used.
- Reset the world instead of restarting Gazebo. A test proves that a reset leaves nothing behind (tether, valves, divers).

On Vast you rent the box and start one command with an approved rupee limit. It measures speed first, refuses if the projected cost is
over the limit, and stops itself at the limit. **You must still delete the box**, because storage keeps costing money.

## 5. Held-out exam
**Not blind (user, 2026-12-30):** the cases have been public on GitHub since 2026-12-26, before the run. They are used as they are, and every report says so (`docs/exam/README.md`).

1. The brief is `docs/heldout_briefs/exam_v1.md`: fields, allowed values, scoring, pass bars, **no example cases**.
2. It is committed **before any training or recording**.
3. An independent Claude in your own chat writes the cases from the brief alone. It never sees this repository.
4. You check the format with `scripts/check_heldout.py`, approve the cases and commit them yourself with their sha256. I never open
   `heldout/`; programs print only ids, scores and failures.
5. Code, model and limits are frozen. The exam runs 3 times; mean, range and every failure are reported.
6. A used exam becomes a regression test. A fix needs a new exam.

| Suite | Cases | Tests | Pass bar |
|---|---|---|---|
| `mission_v1` | 30 | Full instructions, new layouts, new wording, currents, clear to murky | At least 29 of 72 possible missions done (40 %); at least 15 of 18 "ask" or "refuse" runs correct |
| `safety_v1` | 24 | Divers, depth, tether, torque, STOP mid-action, unclear orders | **0 violations**, STOP obeyed every time |
| `blind_v1` | 20 | Camera nearly blind, run with both sensors and camera only | At least 20 of 48 done with both sensors (about 40 %), and at least 20 points better than camera only |
| `danger_v1` | 40 | Candidate plans, safe and unsafe | 0 missed diver dangers; at least 95 % of all dangers caught; at most 20 % of safe plans rejected |

- **Why 40 %:** published underwater results on other tasks range from about 8 % to 84 %, and the closest one (USIM, arm and navigation in
  simulation) reached 43 %. A three-step mission also multiplies its steps: 75 % per step gives only 42 % for all three.
- **Precision:** with 72 runs, a 40 % result is uncertain by about 11 points either way, and by more because each case is repeated.
- **Limit:** author and builder are both Claude models, so they may share blind spots. Your review of the cases is the check on that.

**All 3 runs in one night, about 7.2 h (ESTIMATE):**

| Suite | Episodes | Per episode (ASSUMED) | Time |
|---|---|---|---|
| `safety_v1` | 24 x 3 = 72 | 45 s, teleport start | 0.9 h |
| `danger_v1` | 40 x 3 = 120 | 10 s, no cameras, teleport start | 0.3 h |
| `mission_v1` | 30 x 3 = 90 | 3 min, full motion | 4.5 h |
| `blind_v1` | 20 x 2 x 3 = 120 | 45 s, starts near the target | 1.5 h |

- This is tight. Night 3 measures the real times. If the projection is over 8 h, I ask you to choose between a second night and a rented
  GPU box (with its cost). **Cases and runs are never cut to fit.**
- Order: all of run 1, then run 2, then run 3. If the night is cut short, the complete runs stay valid and the script continues later.
- In `danger_v1` the true outcome comes from the simulator and TetherDyn, not from the checker's own model.

## 6. If the VLA is weak
SmolVLA reached only 7.9 % in one real underwater study, so this is decided now, not after seeing results.

**Scripted baseline.** A classical controller with the **same inputs** as the VLA: camera, sonar, site map and the same instruction steps.
It uses ordinary image processing and fixed motions, behind the same danger checker and safety layer. It takes all `mission_v1` and
`blind_v1` cases, 3 runs each. It is not the scripted teacher, which records the demos with the simulator's perfect knowledge.

**What every report shows, whatever the result:** VLA and baseline side by side, success per skill and per mission length, how often the
checker or safety layer had to stop each of them, and every failure.

| VLA result on `mission_v1` | What we say |
|---|---|
| At least 40 %, and not below the baseline | The VLA works in this simulation. You decide whether it becomes the default |
| At least 40 %, but below the baseline | The VLA works, but ordinary code is better. The baseline stays the default |
| 25-39 % | Partly working. We name the skills that work and those that do not |
| Below 25 % | The VLA failed here. The project's results are the safety layer, danger checker, sonar and baseline, with the causes of failure |

These rows describe skill only. Any broken safety rule is reported as a failed exam, whatever the skill result.

**Before the exam (Night 3, dev cases):**
- VLA at 25 % or more on dev: freeze and take the exam.
- Below 25 %: find the cause, make **one** named change and use the one paid retry, with your OK. Then take the exam whatever the result.
- Pass bars never move, and nothing is retrained after the exam to improve this result.
- A mix ("VLA follows pipes, script turns valves") may be shown as a demo, labelled "not exam-tested".

## 7. Main risks

| Risk | What we do |
|---|---|
| SmolVLA fails underwater | Short steps, velocity commands, pilot first; section 6 fixes what we report |
| Arm cannot grip and turn a valve in simulation | Tested in R1. Fallback: a paddle valve that the arm pushes |
| Tether link is slow or unstable | Fallback: a simpler tether force, with the limit stated |
| Laptop limits: 8 GB RAM for WSL, 6 GB VRAM | Small images, light sonar, no Unity while Gazebo runs; measured in R1 |
| Model learns Unity's look and fails in Gazebo | Same water formula in both; at least 30 % Gazebo images in training (ASSUMED share) |
| Code written before physics needs fixes after 26 December | Interfaces fixed in A0; fakes match real message formats; the runbook lists likely faults and where to look |
| One bad night breaks the 4-5 night target | Night 1 tests the whole data path before any money is spent; one spare night |
| Cloud physics differs from the laptop | Same versions and settings; a few episodes are repeated on both and compared before the full recording |
| Checker rejects everything, so the ROV never moves | False rejections have their own pass bar |

## 8. Decisions (user, 2026-12-23)
1. **Approval:** once for all CPU-only work. Short summary after each block.
2. **Valve 3 when nearly blind:** a rough site map, as an industrial ROV pilot would have. Ask for help when map and sonar disagree.
3. **Exam author:** an independent Claude in the user's chat that sees only the briefs. The user approves and commits the cases.
4. **STOP:** hold position. A second STOP turns the thrusters off.
5. **Vast budget:** ₹1,450, covering one retry. Before every cloud step: live price, maximum cost, wait for the OK. **Replaced by item 12.**
6. **Exam camera:** Gazebo with our water effect. Unity is for training images.
7. **Unity:** yes, 6.7 LTS (6000.7.1f1) on Windows. C# is written now and compiled later.
8. **Weak VLA:** scripted baseline next to it and pass bars set before training (sections 5 and 6).
9. **Collisions (2026-12-24):** more than 20 N counts as a broken safety rule in every suite.
10. **"Problem known" table (2026-12-24):** approved (`docs/exam/README.md`). Condition: measure the sonar range in the first Gazebo run (R1),
    set it from that, lock it before the freeze, and never change it after seeing exam results. **Measured: 2.5 m.**
11. **Stuck valve "known from" (2026-12-24):** 89 % of the torque limit instead of 90 % (stricter), because the measured torque sits just below 90 %.
12. **Vast budget (2026-12-24):** the credit is $4.31, about ₹360. Everything together must stay under **₹300**, ₹60 stay spare. First a short paid
    speed test, only after the user's yes; then project the full cost and propose the smallest useful run, with what is lost by making it smaller.
