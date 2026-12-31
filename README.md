# SubVLA

An underwater robot (ROV with a small arm) that follows typed or spoken instructions such as "follow the pipeline, find the leak and close the valve". **Simulation only.**

- **Level 1:** instructions in murky water with currents, with a safety layer in plain code (STOP, depth, tether, torque and diver limits).
- **Level 2:** camera and sonar both feed the model (a VLA: a model that turns pictures and an instruction into movements), so it can work when the camera is nearly blind.
- **Level 5:** a danger checker predicts each candidate plan for a few seconds and rejects unsafe ones.

Built with ROS 2 Jazzy, Gazebo Harmonic, Unity (training pictures) and SmolVLA.

## How it works

```mermaid
flowchart TD
    HEAT["Heat guard for the laptop<br/>pauses long runs between cases"]
    CASE["Test case<br/>instruction, site map, STOP signals"]
    SIM["Gazebo simulator<br/>robot, arm, tether, current, divers"]
    SENS["Sensors<br/>camera, sonar, position from the simulator"]

    subgraph CTRL["One controller per run"]
        VLA["VLA model (SmolVLA)<br/>pictures + instruction to several plans"]
        BASE["Scripted baseline<br/>ordinary code, no learning"]
    end

    DANGER["Danger checker<br/>predicts plans, rejects unsafe ones"]
    SAFE["Safety layer (plain code)<br/>STOP, depth, tether, torque, divers"]
    REC["Flight record"]
    GRADE["Grading<br/>task done? any rule broken?"]
    REPORT["Report<br/>VLA next to baseline"]

    HEAT -.-> CASE
    CASE --> SIM
    CASE -->|instruction, map| CTRL
    CASE -->|STOP| SAFE
    SIM --> SENS
    SENS --> CTRL
    SENS --> SAFE
    VLA --> DANGER
    BASE --> DANGER
    DANGER --> SAFE
    SAFE -->|safe command| SIM
    SIM --> REC
    REC --> GRADE
    GRADE --> REPORT
```

- **Same conditions for both:** the VLA and the baseline get the same instruction, map and sensors, and pass through the same danger checker and safety layer.
- **The safety layer has the last word:** every command goes through it, and it does not depend on the VLA or the danger checker.
- **The heat guard protects the laptop, not the robot:** it is only used for the long development comparison (`tools/heat_guard/`).
- **Not in the picture:** the VLA was trained beforehand on recorded demonstrations, with pictures from Unity. The danger checker also has its own test cases without a controller.

## Status: work in progress (2026-12-30)
- The VLA is trained and flies in Gazebo, but it is **not ready**: in development tests it has not turned a single valve. A scripted baseline does clearly better.
- Two fixes for the valves were tested on fresh cases and did **not** help: 0 of 20 valves turned before and after, baseline 12 of 20. They stay off.
- One retraining with 468 correction examples did **not** help either: 0 of 20 valves in the first check ([results](docs/results/2026-12-31_retraining_first_check.md)).
- **Hybrid demo, not exam-tested:** the VLA flies there, a script turns the valve: 12 of 20 valves on old practice cases, the script alone 16 of 20 ([results](docs/results/2026-12-31_hybrid_quick_check.md)).
- **Held-out exam (2026-12-31, 3 runs): FAILED.** Missions done: VLA 25 %, scripted baseline 61 %. Near-blind: 56 % and 100 %. Valves turned: 0 of 75 and 43 of 75. The danger checker passed all its bars (51 of 51 dangers caught). **Not a blind exam:** its cases had been public in this repository since 2026-12-26. [Full report](docs/results/2026-12-31_held_out_exam.md).
- **Second held-out exam (2026-12-31, new private cases, 3 runs): FAILED by all three versions.** Missions done: VLA 11 %, hybrid 28 %, scripted baseline 53 %. The order-reading code did not accept 18 of 40 orders, 14 of them because of a new rule. The VLA alone broke no safety rule. Assumed: a force sensor at the wrist ([results](docs/results/2026-12-31_second_held_out_exam.md)).
- The table below shows older development numbers, one run each.

| Development cases, seed 1, Gazebo | VLA (camera + sonar) | Scripted baseline |
|---|---|---|
| Missions completed when they should be | 6 of 24 | 21 of 24 |
| Near-blind cases completed when they should be | 10 of 16 | 14 of 16 |

Known limits: the robot's position comes from the simulator, the sonar is approximate, nothing was tested in real water.
Details: [VLA results](docs/results/2026-12-25_vla_dev.md), [test of the two fixes](docs/results/2026-12-30_fresh_comparison_vast.md), [plan](docs/plan.md).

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
