# SubVLA

An underwater robot (ROV with a small arm) that follows typed or spoken instructions such as "follow the pipeline, find the leak and close the valve". **Simulation only.**

- **Level 1:** instructions in murky water with currents, with a safety layer in plain code (STOP, depth, tether, torque and diver limits).
- **Level 2:** camera and sonar both feed the model (a VLA: a model that turns pictures and an instruction into movements), so it can work when the camera is nearly blind.
- **Level 5:** a danger checker predicts each candidate plan for a few seconds and rejects unsafe ones.

Built with ROS 2 Jazzy, Gazebo Harmonic, Unity (training pictures) and SmolVLA.

## Status: work in progress, paused (2026-12-26)
- The VLA is trained and flies in Gazebo, but it is **not ready**: in development tests it has not turned a single valve. A scripted baseline does clearly better.
- Two fixes for the valves exist, off by default. Their before/after test is unfinished (134 of 318 cases).
- The held-out exam has **not** been run. All numbers so far are development numbers, one run each.

| Development cases, seed 1, Gazebo | VLA (camera + sonar) | Scripted baseline |
|---|---|---|
| Missions completed when they should be | 6 of 24 | 21 of 24 |
| Near-blind cases completed when they should be | 10 of 16 | 14 of 16 |

Known limits: the robot's position comes from the simulator, the sonar is approximate, nothing was tested in real water.
Details: [VLA results](docs/results/2026-12-25_vla_dev.md), [paused comparison](docs/results/2026-12-26_fresh_comparison_paused.md), [plan](docs/plan.md).

## Run the tests
Offline tests: no Gazebo, GPU or trained model needed. On Linux with Python 3:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
scripts/test.sh
```

Some tests may need files that are not in git (trained models, recordings); a fresh clone has not been tried yet. Simulation runs: [runbook](docs/runbook.md).

## Licence
MIT, see [LICENSE](LICENSE). It covers this project's own code, `ros2_ws/` included. `third_party/tetherdyn/` is a changed copy of TetherDyn under the Apache License 2.0 (its own
LICENSE is in that folder; the changes are listed in [provenance](docs/provenance.md)). Trained models and training data are not included.
