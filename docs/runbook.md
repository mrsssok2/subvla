# Runbook: one command per heavy run
Before every run: laptop plugged in, Unity and other heavy programs closed, no other project on the machine. Every command waits for the shared lock,
can be started again after a stop (it continues) and leaves a `SUMMARY.md`. **Stop a run:** Ctrl+C once, then wait for the summary (up to 2 minutes).

| Stage | Command | Read afterwards |
|---|---|---|
| Night 1: does everything work together? | `scripts/run_night.sh night1` | `results/nights/night1/SUMMARY.md`, `results/r2/SUMMARY.md`, look at `results/samples/unity/sheet.jpg` |
| Night 2: all demonstrations and pictures | `scripts/run_night.sh night2` | `results/nights/night2/SUMMARY.md`, look at `results/demos/unity/sheet.jpg` |
| Check the demos before paying for anything | `.venv/bin/python scripts/check_demos.py results/demos` | it must end with OK; look at every NOTE |
| Paid speed test (approved: at most ₹45) | `vla_box.py pack results/demos --limit 40`, then `scripts/vast_speed_test.py run --max-inr 45 --sha256 ...` | `results/speed_test/speed_test.json`; the box is deleted by itself, `vast_speed_test.py clean` checks it |
| Pack for the box (needs all code committed) | `.venv/bin/python scripts/vla_box.py pack results/demos` (`--unity` with `SUBVLA_FLAGS=unity_images`) | prints sha256 and the commands for the box |
| **Your OK with the live price**, then rent, upload, speed test | on the box: `python3 scripts/vla_box.py box --model camera_sonar --inr-per-hour PRICE --max-inr LIMIT --pilot` | its projected cost |
| Full training on Vast (approved: at most ₹250 for everything), from the main folder | `scripts/vast_train.py pack results/dataset`, `plan` (free), then `run --max-total-inr 250`; after a dead box `run --max-total-inr 250 --resume` | `results/training/SUMMARY.md`, small checkpoints in `results/training/light/`; the box is deleted by itself. The laptop must stay on and awake, with a VPN that opens high ports |
| Unpack the model | `.venv/bin/python scripts/vla_box.py unpack FILE SHA256`, then enter the path in `config/exam.yaml` | |
| Night 3: rehearsal on development cases | `scripts/run_night.sh night3` | `results/dev/vla/DEV_SUMMARY.md`, `results/dev/baseline/DEV_SUMMARY.md` |
| **Your OK**, then the freeze | `.venv/bin/python scripts/exam.py freeze --user-ok "your words"`, commit `docs/exam/freeze.json` | |
| Night 4: held-out exam | `scripts/run_exam.sh` | `results/exam/vla/SUMMARY.md` |
| Night 5: baseline on the exam | `scripts/run_exam.sh --controller baseline` | `.venv/bin/python scripts/exam.py report` |

One step again: `scripts/run_night.sh night1 --again expert`. Steps, order and time limits: `config/nights.yaml`.

## If something goes wrong
| You see | Likely cause | What to do |
|---|---|---|
| "held by ..." and nothing happens | Another project has the lock | Wait. Never delete the lock |
| A step is "skipped": memory or disk | Other programs, or C: under 20 GB | Close programs, make room, start again |
| `NoRecord` in simulation errors | Gazebo gave no result within 20 minutes or crashed | The log is in the run's `raw/` folder. One or two are normal, many are a fault |
| Unity: "No valid Unity Editor license" | Licence not active | Open Unity Hub, sign in, start again |
| Unity: "Multiple Unity instances" | The project is open in the editor | Close that window |
| "the model server did not start" | Wrong model path, or GPU memory full | Check `models:` in `config/exam.yaml`; close programs that use the GPU |
| "code has changes that are not committed" | Packing wants a known version | Commit, pack again |
| The exam says STOP after a change | The freeze protects the exam | Undo the change. Never edit the freeze |
