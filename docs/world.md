# The simulated world (block A5)
| Part | File | In short |
|---|---|---|
| Sizes and places of everything | `subvla_core/layout.py` | One list, used by Gazebo and by the offline simulator, so they cannot drift apart |
| Robot, thrusters, water forces, controller | `subvla_core/rov.py` | Same code offline and in Gazebo |
| Gazebo world | `subvla_core/sdf.py`, `gazebo_sim.py` | Runs in fixed steps of 4 ms and waits for its pictures, so a slow computer does not change a result |
| Offline simulator | `subvla_core/toy_sim.py` | Same interface, no contacts, quick. **A pass here is not a physics pass** |
| Murky water, sonar, tether | `water.py`, `sonar.py`, `tether.py` | Water formula on the clear picture; sonar from a fan of rays; tether from TetherDyn |
| Scripted teacher | `subvla_core/pilot.py` (`teacher`) | Knows everything. Used for demonstrations |
| Scripted baseline | `pilot.py` (`baseline`), `perception.py`, `language.py` | Knows only map, instruction, camera and sonar. Compared with the VLA in the exam |
| One episode | `subvla_core/episode.py` | pilot, danger checker (flag), safety layer, simulator, record |
| ROS 2 nodes | `ros2_ws/src/subvla_ros`, logic in `subvla_core/nodes.py` | For live runs. **The exam does not use them**: it calls the same classes step by step |
| Exam backend | `subvla_core/gazebo_backend.py`, `worker.py` | One container, a fresh Gazebo process per episode. `heldout/` is hidden from the container |

**First Gazebo run:** `scripts/run_r1.sh` (takes the machine lock, continues where it stopped). Result: `results/r1/SUMMARY.md`.

**Live, inside the ROS image:** `colcon build` in `ros2_ws`, then `ros2 launch subvla_ros live.launch.py case:=FILE.yaml`
(`sim:=toy` works without Gazebo). STOP is a message on `/subvla/keys`.

## Limits, to be said with every result
- Position, speed and diver positions come from the simulator.
- The sonar is geometry with assumed echo strengths, speckle and blur. It is not acoustics.
- The robot is a simplified BlueROV2 Heavy with an own simple arm: boxes instead of the maker's shapes. Mass and drag are from `blue`;
  added mass, thruster force, righting force and valve friction are ASSUMED. Arm and tool are neutral in water.
- Bubbles are drawn balls, not a flow. A leak pushes nothing.
- The tether pulls at the robot and catches on pipes and posts, but does not catch on valves or divers.

## Elsewhere
- The danger checker is one class for the exam and the live nodes: `subvla_core/gate.py` (flag `danger_checker`). In the live nodes it is tested
  offline only. Without a fresh tether shape it holds.
- Spoken orders and the VLA are in `docs/vla.md` (A6).
