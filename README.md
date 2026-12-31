# SubVLA

<img src="docs/media/subvla_demo.gif" alt="Demo film in three shots: hybrid at a valve, VLA along a pipeline, danger checker near a diver" width="640">

*Chosen successes on practice scenes in Gazebo, not an exam. **The project failed both of its held-out exams:** [results](#results-finished-on-2026-12-31-both-exams-failed).*

An underwater robot (ROV with a small arm) that follows typed or spoken instructions such as "follow the pipeline, find the leak and close the valve". **Simulation only.**

## Tech stack
| Part | Used here |
|---|---|
| Simulator | Gazebo Harmonic (`gz-sim` 8) with the DART physics engine, driven through its Python interface. Tether: TetherDyn 1.2.0 (Rust, changed copy) |
| Robotics framework | ROS 2 Jazzy: nodes for live runs. The exams call the same code directly, without the nodes |
| Robot model (VLA: pictures and an instruction in, movements out) | SmolVLA, trained further from `lerobot/smolvla_base` |
| Training library | LeRobot 0.4.2 |
| Machine learning | PyTorch 2.7.1 with CUDA 12.6, Hugging Face Transformers 4.57.6 (exam machines) |
| Training pictures | Unity 6000.7.1f1 for part of the demonstrations, Gazebo's camera for the rest |
| Speech | Orders read aloud by Piper 1.8.0, understood by Whisper large-v3-turbo (faster-whisper 1.2.1) |
| Languages | Python (3.12 on the exam machines), C# for Unity, Bash |
| Cloud GPU | Rented RTX 4090 on Vast.ai, for training and the exams |
| Containers | Docker: `ros:jazzy-ros-base` on the rented machines for the exams and the retraining, `pytorch/pytorch:2.7.1-cuda12.6-cudnn9-runtime` for the main training |
| Testing | pytest: 808 offline tests, with a small simulator of our own instead of Gazebo |

## What it should do
- **Level 1:** instructions in murky water with currents, with a safety layer in plain code (STOP, depth, tether, torque and diver limits).
- **Level 2:** camera and sonar both feed the model (a VLA: a model that turns pictures and an instruction into movements), so it can work when the camera is nearly blind.
- **Level 5:** a danger checker predicts each candidate plan for a few seconds and rejects unsafe ones.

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
- **The hybrid is not in the picture:** there, the VLA flies and the baseline's valve script takes over at the valve.
- **Also not in the picture:** the VLA was trained beforehand on recorded demonstrations, with pictures from Unity. The danger checker also has its own test cases without a controller.

## Results: finished on 2026-12-31, both exams failed
**The learned model (VLA) is not good enough for the job, and an ordinary script does clearly better.** The project ends here. What was measured:

| 3 runs per exam | VLA alone | Hybrid | Scripted baseline |
|---|---|---|---|
| **First held-out exam:** missions done | 18 of 72 | not run | 44 of 72 |
| Near-blind missions done, camera + sonar | 27 of 48 | not run | 48 of 48 |
| Valves turned | **0 of 75** | not run | 43 of 75 |
| Flights with a broken safety rule | 9 | not run | 3 |
| **Second held-out exam, new cases:** missions done | 8 of 72 | 20 of 72 | 38 of 72 |
| Near-blind missions done, camera + sonar | 5 of 48 | 7 of 48 | 15 of 48 |
| Valves turned, of those it got to try | **0 of 51** | 21 of 55 | 36 of 63 |
| Flights with a broken safety rule | 0 | 2 | 3 |

**Hybrid** means: the VLA flies there, a script turns the valve. The two exams have different cases, so their numbers cannot be compared with each other.

<img src="docs/media/hybrid_valve_closed.jpg" alt="The robot above a pipeline, its arm over valve 4, display: valve closed 97 %" width="640">

*Hybrid, practice scene, not an exam: the VLA flew there, the script closed valve 4 to 97 %. The VLA alone has never turned a valve.*

**What works**
- The VLA alone can follow a pipeline: 49 of 63 such steps in the first exam (picture 1).
- The safety layer: all 72 safety flights of the second exam passed (VLA and hybrid). In the first exam one safety case failed in all three runs.
- The danger checker caught every dangerous plan in both exams (51 of 51 and 36 of 36; picture 2).

<img src="docs/media/vla_follows_pipeline.jpg" alt="The robot flies along a pipeline with a leaking flange" width="640">

*Picture 1. VLA alone, practice scene, not an exam: it follows pipeline A. The small picture is the robot's own view in murky water.*

<img src="docs/media/danger_checker_asks_for_help.jpg" alt="Wide view: robot, three pipelines and the diver as a dark ball; display: robot stopped, asks for help" width="640">

*Picture 2. Danger checker, practice scene, not an exam: the robot (blue) stopped 3.0 m from the diver (dark ball) and asks for help.*
*"Unsafe plans rejected: 477" is not 477 separate dangers. The VLA proposes several plans again and again, and every rejected proposal counts: 477 of 1,263, all in this one situation. Some of them may have been safe: the checker is too careful, see below.*

**What does not work**
- **The VLA alone never turned a valve in any test.** Two code fixes and one retraining did not change that ([why it does not grasp](docs/results/2026-12-31_why_the_vla_never_grasps.md)).
- The danger checker is too careful: in the second exam it rejected 24 of 84 safe plans (bar: at most 20 %).
- In the second exam the order-reading code, not the VLA, turned away 18 of 40 orders, 14 of them because of one new rule.
- A last round of three repairs missed all its bars in Gazebo and stays switched off ([last check](docs/results/2026-12-31_last_check.md)).

**Read the numbers with this in mind**
- Simulation only. The robot's position comes from the simulator, the sonar is approximate, nothing was tested in real water.
- The first exam was **not blind**: its cases had been public in this repository since 2026-12-26, before the run. The cases of the second were private; only their checksums were published before.
- The second exam and the last check assume a force sensor at the robot's wrist.

Reports with every failure: [first exam](docs/results/2026-12-31_held_out_exam.md), [second exam](docs/results/2026-12-31_second_held_out_exam.md). All other results: [docs/results](docs/results). Plan and rules: [plan](docs/plan.md).

## Demo film
Three shots in Gazebo: the hybrid turns a valve, the VLA alone follows a pipeline, the danger checker blocks plans near a diver. They are chosen successes on practice scenes, not exam flights; all tries, also the failed ones, are listed in the [last check](docs/results/2026-12-31_last_check.md#the-demo-film).
The GIF at the top is a small version at double speed, on top of the speed written in the picture. The full film (MP4) is not in git. `tools/last_check/` records and cuts it.

## Run the tests
Offline tests: no Gazebo, GPU or trained model needed. On Linux with Python 3:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
scripts/test.sh
```

Tried in a fresh clone on 2026-12-31: 808 tests passed. Simulation runs: [runbook](docs/runbook.md).

## Licence
MIT, see [LICENSE](LICENSE). It covers this project's own code, `ros2_ws/` included. `third_party/tetherdyn/` is a changed copy of TetherDyn under the Apache License 2.0 (its own
LICENSE is in that folder; the changes are listed in [provenance](docs/provenance.md)). Trained models and training data are not included.
