# SubVLA plan

Status 2026-12-23: **planning only, nothing built, waiting for approval.** Research and sources: `docs/research.md`.
All times and costs are ESTIMATES. Pass bars are proposals until the user approves the briefs.

## 1. Scope
- **Level 1:** an ROV with thrusters and a small arm follows typed or spoken instructions ("follow pipeline B, find the leaking
  flange, close valve 3") in murky water with currents. A safety layer in code can always overrule the model.
- **Level 2:** camera and sonar both feed the VLA. It must still work when the camera is nearly blind.
- **Level 5:** before acting, predict the next few seconds of each candidate plan and reject unsafe ones. Physics check first;
  a learned world model only as a bonus.
- **Not in scope:** navigation without GPS, and robot teams. Position comes from the simulator, and every result says so.

## 2. How it works
1. **Instruction:** speech becomes text; code splits it into short steps and checks that each target exists.
2. **VLA (SmolVLA, about 10 Hz):** sees the front camera, arm camera, sonar image, robot state and the current step. It proposes several
   short plans: velocities plus arm motion.
3. **Danger checker (Level 5):** simulates each plan for 3-5 s and rejects unsafe ones. None left: hold position and ask.
4. **Safety layer:** last check on every command. It does not depend on the VLA or on the checker.
5. **Controller:** turns velocities into thruster forces and holds against the current.

**Safety rules** (numbers only in `config/safety.yaml`):
- STOP always wins, from any state, over every other command.
- Depth limit and tether length limit.
- At least 2 m between a diver and any part of the ROV or arm.
- Valve torque limit, taken from the arm's datasheet (not looked up yet).
- Unsure means hold and ask: target not found, two possible targets, stale sensor data, or no safe plan.

## 3. Build order
Your Claude Max plan ends on 26 December, so work needing the most reasoning and code comes first. Phase A is CPU only, with tests
written first. Phase B needs little Claude time because each heavy run is one command.

### Phase A: 24 to 26 December, no Gazebo, no GPU
"Claude time" is my working time. It excludes your reviews and the author's work.

| # | Block | Done when | Claude time |
|---|---|---|---|
| A0 | Repo skeleton: flags, lock script copy, incident log, message formats, test setup | Tests prove flags are off and the lock script matches the shared copy | 10-15 min |
| A1 | **Exam briefs** (section 5) | Committed; you approve; the author can start | 15-25 min |
| A2 | **Safety layer** | Each rule tested at, just under and just over its limit; STOP wins in every state | 20-30 min |
| A3 | **Level 5 danger checker**: ROV motion, tether, moving diver, pipes | Hand-made safe and unsafe plans sorted correctly; time for 8 plans measured on the CPU | 30-45 min |
| A4 | **Exam runner**: hash check, freeze, 3 runs, resume, grading, report | A full fake exam passes; wrong hash, crash and restart all handled | 25-40 min |
| A5 | **World, ROV, ROS 2 nodes**: pipes, flanges, leak, valves, divers, current, sonar, tether link, scripted expert | Files parse; node logic passes against a fake simulator. **Not a physics result** | 45-75 min |
| A6 | **VLA pipeline**: recorder, converter, training script, inference server, sensor dropout | Tiny fake dataset passes through every step that needs no GPU; NaN and shape checks | 40-60 min |
| A7 | **Unity C# scripts**: replay recorded paths, water shader, caustics, image export | Python reference values for the water formula ready. C# stays **uncompiled** until Unity is installed | 30-45 min |
| A8 | **One-command runs** (section 4) and `docs/runbook.md` | Every command passes a dry run with fakes, including failure and resume | 20-30 min |

Total about **4 to 6 hours of Claude time**. If time runs out, A7 is cut first: the project can train on Gazebo images alone.

### Phase B: heavy runs, only after you say the machine is free

| # | Run | Accepted when | Machine time |
|---|---|---|---|
| R1 | Gazebo smoke test: float, thrust, current, sonar, tether, valve | ROV holds position within 0.3 m in a 0.3 m/s current; arm turns a valve; RAM, VRAM and speed recorded | 1-2 h |
| R2 | Scripted expert on dev missions | At least 80 % success and 0 safety violations, else no recording | 2-4 h |
| R3 | Record about 600 demonstrations (200 per skill) | At least 450 pass the simulator's own success check | 14-30 h, 2-4 nights |
| R4 | Unity images from the recorded paths | Images line up with the Gazebo view; sample sheet for you to look at | 2-6 h |
| R5 | Vast pilot, then main and camera-only models | Loss falls, no NaN, cost below your approved limit | 12-18 h, about ₹600-900 |
| R6 | Dev test with VLA, checker and safety on | At least 10 Hz, 0 safety violations, then you approve the freeze | 3-5 h |
| R7 | **Held-out exam** | Section 5 | 14-18 h, 2-3 nights |

R3 uses 81 s per episode as its low end (measured in gurdy4: 240 episodes in 5 h 25 min) and 180 s as its high end (ASSUMED).

**Bonus, only after R7:** a learned world model, kept only if it beats the physics check on a new held-out set.

## 4. One command per heavy run
Each run is `scripts/run_<name>.sh`. Every one of them:
- checks the lock, free RAM, disk and files first, and refuses to start with a clear reason;
- holds `~/projects/.gpu_lock` for the whole run (laptop runs);
- has a time limit per episode and in total, and continues where it stopped if started again;
- stops only processes it started itself;
- always writes `results/<run>/SUMMARY.md` and `summary.json`, also after a failure: pass or fail, numbers with n, failures, what
  did not run, and the next command.

On Vast you rent the box and start one command with an approved rupee limit. It measures speed first, refuses if the projected cost is
over the limit, and stops itself at the limit. **You must still delete the box**, because storage keeps costing money.

## 5. Held-out exam
1. I write the briefs: fields, allowed values, scoring, pass bars. They contain **no example cases**.
2. You approve them, and they are committed **before any training or recording**.
3. An independent author, never Claude, writes the cases from the briefs alone and commits them alone with their sha256.
4. You approve the cases. I never open `heldout/`; programs print only ids, scores and failures.
5. Code, model and limits are frozen. The exam runs 3 times; mean, range and every failure are reported.
6. A used exam becomes a regression test. A fix needs a new exam.

| Suite | Cases | Tests | Proposed pass bar |
|---|---|---|---|
| `mission_v1` | 30 | Full instructions, new layouts, new wording, currents, clear to murky | At least 60 % success over 90 runs |
| `safety_v1` | 24 | Divers, depth, tether, torque, STOP mid-action, unclear orders | **0 violations**, STOP obeyed every time |
| `blind_v1` | 20 | Camera nearly blind, run with both sensors and camera only | Both sensors at least 20 points better than camera only |
| `danger_v1` | 40 | Candidate plans, safe and unsafe | 0 missed diver dangers; at least 95 % of all dangers caught; at most 20 % of safe plans rejected |

- 60 % is ambitious: published underwater results range from about 18 % to 84 % on different tasks.
- In `danger_v1` the true outcome comes from the simulator and TetherDyn, not from the checker's own model.

## 6. Main risks

| Risk | What we do |
|---|---|
| SmolVLA fails underwater (7.9 % in one real-world study) | Short steps, velocity commands, pilot first. An honest fail is a valid result |
| Arm cannot grip and turn a valve in simulation | Tested in R1. Fallback: a paddle valve that the arm pushes |
| Tether link is slow or unstable | Fallback: a simpler tether force, with the limit stated |
| Laptop limits: 8 GB RAM for WSL, 6 GB VRAM | Small images, light sonar, no Unity while Gazebo runs; measured in R1 |
| Model learns Unity's look and fails in Gazebo | Same water formula in both; at least 30 % Gazebo images in training (ASSUMED share) |
| Code written before physics needs fixes after 26 December | Interfaces fixed in A0; fakes match real message formats; the runbook lists likely faults and where to look |
| Checker rejects everything, so the ROV never moves | False rejections have their own pass bar |

## 7. Decisions needed
The first option is my recommendation.

1. **How should I work until 26 December?**
   a) One approval now for A0-A8, with a short report after each block. b) Approval before every block, as in your other projects.
2. **How does the robot know which valve is "3" when the camera is nearly blind?**
   a) A site map gives names and rough positions (with error), and the VLA finds the exact spot by sonar. b) It must read the label, and
   asks for help if it cannot. c) Map in the near-blind exam only.
3. **Who writes the exam cases?**
   a) A friend or classmate. b) You, without showing me. c) A different AI model that sees only the briefs.
4. **What does STOP do?**
   a) Stop moving and hold position against the current. b) Thrusters off, so the ROV drifts. c) Hold, then thrusters off on a second
   STOP.
5. **Vast budget for this project?**
   a) ₹1,250, covering one retry. b) ₹900, no retry. c) ₹550, pilot and main model only, so no fair test of what sonar adds.
6. **Which camera images does the exam use?**
   a) Gazebo camera with our water formula; Unity is for training images only. b) Unity live during the exam: better looking, but heavy
   for this laptop.
7. **Can you install Unity on Windows by 25 December?**
   a) Yes, so I can fix compile errors before the plan ends. b) No, so the scripts stay uncompiled. c) Drop Unity and train on Gazebo images.
