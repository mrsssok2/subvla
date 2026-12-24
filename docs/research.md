# SubVLA research (2026-12-23)

Desk research only. **Nothing here was installed, built or run.** "Read" means I read the repository files or docs page.
"Reported" means a paper or a web page says so and I did not check it further. Prices are snapshots.

## 1. Short answer

| Need | Exists for Jazzy + Harmonic? | What we do |
|---|---|---|
| Buoyancy, thrusters, drag, current | **Yes**, built into Gazebo (gz-sim 8) | Use it |
| ROV with arm | **Yes, as a description**: `blue` (jazzy branch), BlueROV2 Heavy + Reach arm, MIT | Use it, add our own controller |
| Imaging sonar | **Partly**: DAVE's plugin, only at an old commit and only with CUDA | Build a light sonar from Gazebo's GPU lidar; DAVE is optional |
| Tether | **No** ready plugin for Harmonic | Connect the TetherDyn solver ourselves |
| Murky camera in Gazebo | **Partly**: DAVE has a simple underwater camera | Build our own water image model |
| Unity murk, colour loss, caustics | **Partly**: HDRP water; not per colour channel as far as I found | Build our own shader, same formula as in Gazebo |
| Pipes, flanges, leak, valves, divers | **No** suitable set found | Build |
| VLA that takes sonar | **None found** | Build |

## 2. Underwater physics
- **Buoyancy, Thruster and Hydrodynamics** are standard gz-sim 8 systems. Hydrodynamics follows Fossen's equations and
  listens for a current on `/ocean_current`.
  [tutorial](https://gazebosim.org/api/sim/8/underwater_vehicles.html),
  [Hydrodynamics](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1Hydrodynamics.html),
  [theory](https://gazebosim.org/api/sim/8/theory_hydrodynamics.html)
- That current is one vector for the whole vehicle. We publish a slowly changing one from our own node.
- **ApplyLinkWrench** exists in gz-sim 8. It lets our node push the tether's pull onto the ROV.
  [class page](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1ApplyLinkWrench.html)
- **DAVE / POSIM warning.** Many pages say DAVE targets Jazzy + Harmonic. That is out of date: its `ros2` branch moved to ROS 2
  Lyrical + Gazebo Jetty on 2026-09-09. The last Jazzy/Harmonic commit is `d2121a5` (2026-09-08), and its successor POSIM is
  Lyrical + Jetty only. We can pin `d2121a5` but should expect no fixes for it.
  [DAVE](https://github.com/IOES-Lab/dave), [POSIM](https://github.com/IOES-Lab/POSIM)

## 3. ROV with an arm
- **Pick: [`blue`](https://github.com/Robotic-Decision-Making-Lab/blue), branch `jazzy`** (`03dfe07`, 2025-03-23, MIT). It has a
  `bluerov2_heavy_reach` description with Gazebo hydrodynamics and T200 thrusters.
- The arm is a Reach Alpha 5 from [`reach`](https://github.com/Robotic-Decision-Making-Lab/reach). Its README lists Jazzy, but
  there is no `jazzy` branch, so we pin a `main` commit. I have not checked its licence text.
- `blue` drives the thrusters through ArduSub. We replace that with a small velocity controller, so there is one program less to run.
- Not chosen:
  - [`bluerov2_gz`](https://github.com/clydemcqueen/bluerov2_gz): Harmonic, but no arm, and I found no licence file.
  - [`uvms-simulator`](https://github.com/edxmorgan/uvms-simulator): right robot, but AGPL and a ros2_control simulator.
  - [`angler`](https://github.com/Robotic-Decision-Making-Lab/angler): superseded by `blue` and `reach`.

## 4. Sonar
- DAVE's multibeam sonar at `d2121a5` is written for gz-sim 8, but its build file **skips the plugin when CUDA is missing**. It would
  share our 6 GB GPU with Gazebo and the VLA. I have not tested whether it works under WSL.
  [GSoC 2025 report](https://discourse.openrobotics.org/t/gsoc-2025-migrating-and-optimizing-dave-s-physics-based-sonar-plugin-for-ros-2-and-gazebo-harmonic/49835)
- **Our choice:** a "light sonar". Gazebo's GPU lidar gives range and reflectivity; our code turns it into a range-bearing
  image and adds speckle, blur, dropouts and shadows. It loses height information like a real imaging sonar.
- **Limit to state in every result:** it is a geometric approximation, not acoustic physics.

## 5. Tether
- Search found no Harmonic underwater tether plugin. Published Gazebo tethers are chains of small links
  ([underwater example](https://arxiv.org/html/2508.02264v1)).
- POSIM has a tether and winch plugin, but on an **unmerged branch** and for Jetty (`gz-sim 10`).
- Its solver, [TetherDyn](https://github.com/IOES-Lab/TetherDyn), runs **without Gazebo or ROS** (Rust, C interface, Apache 2.0).
- **Our choice:** TetherDyn moves the simulated tether; the danger checker uses its own simpler tether code. Two separate models mean
  the checker is not graded against itself.

## 6. Alternative simulator
[Stonefish](https://github.com/patrykcieslak/stonefish) covers the most in one package: sonar, cables, colour-dependent water, ROS 2.
Two underwater VLA papers use it. It is GPL v3 and not Gazebo, so it is only the fallback if Gazebo fails stage R1. Its docs say
cables cannot collide with themselves or each other.

## 7. Unity
- HDRP's water system has absorption distance, scattering colour, caustics and an underwater view.
  [properties](https://docs.unity3d.com/Packages/com.unity.render-pipelines.high-definition@17.2/manual/settings-and-properties-related-to-the-water-system.html),
  [underwater view](https://docs.unity3d.com/Packages/com.unity.render-pipelines.high-definition@17.2/manual/water-underwater-view.html)
- I found no Unity-published HDRP minimum VRAM and no confirmed recipe for HDRP rendering on a cloud Linux box.
- [MARUS](https://github.com/MARUSimulator/marus-core) (Apache 2.0) is a Unity marine simulator with sonar scripts and an underwater
  shader, but targets Unity 2021.3. We use it as reading material.
- **Our choice** (changed in A7: Unity's built-in renderer instead of URP, see `docs/unity.md`): our own water shader, from the
  [revised underwater image model](https://openaccess.thecvf.com/content_cvpr_2018/papers/Akkaynak_A_Revised_Underwater_CVPR_2018_paper.pdf)
  (each colour fades at its own rate, and haze is added with distance), plus projected caustics. The same formula in Python murks
  the Gazebo camera, so training and exam water match, and the formula can be tested without Unity.
- **On this laptop** (2026-12-24): Unity 6000.7.1f1 is installed. Its own compiler checks our C# without starting Unity.

## 8. Underwater VLAs so far (reported)

| Work | Result | Lesson |
|---|---|---|
| [USIM / U0](https://arxiv.org/abs/2510.07869) | 3B model, about 25 h of data, 43.1 % success | A large model is still far from solved |
| [Embodied at Sea](https://arxiv.org/abs/2610.38199) | Real BlueROV2; ACT 47.9 % vs **SmolVLA 7.9 %** on marine tasks | SmolVLA can fail badly here; velocity and depth commands instead of raw thrusters |
| [AquaAct](https://arxiv.org/abs/2610.25534) | Best of 7 policies: 18-20 % of episodes | Long tasks are hard |
| [AquaWAM](https://arxiv.org/abs/2609.33299) | 72.6 %; predicts outcomes before choosing | Supports Level 5 |
| [NereidVLA](https://arxiv.org/abs/2611.24864) | 8B, 84.4 % in simulation, 32 GPUs | Out of our budget |

None of the five uses sonar as an input, as far as the text I read shows. [SonarLLM](https://arxiv.org/abs/2608.24325) reports that sonar helps
more as turbidity rises (gain 6 to 36 points), but that is perception, not control.

## 9. The VLA: SmolVLA (450M)
**Why:** it is the only candidate with proof on this laptop. From gurdy4's committed results:
- fine-tuned on a Vast RTX 4090: 12,000 steps, batch 64, 188 training episodes;
- ran at 10 Hz on the RTX 4050, 95th-percentile latency 33.5 and 40.3 ms (1,980 and 2,730 calls);
- 85/90 held-out grasps, against 57/90 for the scripted grasp.

That was one short grasp, not an underwater mission. A third image and several candidate plans will be slower: **not measured**.

**Training size:** LeRobot says 20,000 steps take about 4 h on one A100 and suggests at least 50 episodes per task.
[SmolVLA docs](https://huggingface.co/docs/lerobot/smolvla),
[hardware guide](https://huggingface.co/docs/lerobot/main/hardware_guide)

**Lowering the SmolVLA risk:** the VLA handles one short instruction at a time ("close valve 3") and outputs velocities and arm
motion. Ordinary code keeps the ROV stable and orders the steps.

**How sonar enters**
1. **First: sonar as a picture.** The base model accepts three cameras. Slots 1 and 2 are the front and arm cameras; slot 3 is
   the sonar image. No model surgery, 64 tokens per image.
2. **Sensor dropout:** during training the camera is sometimes blacked out or fully murky, and sometimes the sonar is, so the model
   learns to use either.
3. **Only if 1 fails the near-blind dev test:** a small sonar encoder with its own tokens. [AT-VLA](https://arxiv.org/abs/2605.07308) reports
   that new tokens can damage a pretrained model, so this is not the first choice.

**A limit sonar cannot fix:** sonar cannot read a painted "3" or "B". When the camera is nearly blind, the robot can only know
which valve is number 3 from a site map plus its position. See question 2 in `plan.md`.

## 10. Vast.ai cost (ESTIMATE)
- Prices (reported): RTX 4090 median **$0.47/h** (2026-12-13); A100 80 GB median $0.80 to $1.41/h depending on the source.
  Your own box on 2026-12-03 cost $0.399/h.
  [source 1](https://dev.to/frasertests/vastai-review-2026-what-a-gpu-really-costs-on-a-marketplace-and-the-storage-rule-that-bites-137e),
  [source 2](https://www.thundercompute.com/blog/vast-ai-vs-thunder-compute)
- Rate: **₹92.7 per dollar** (2026-12-23, [source](https://tradingeconomics.com/india/currency)). RTX 4090 = about ₹44/h.

| Run on an RTX 4090 | Hours (ESTIMATE) | Cost (ESTIMATE) |
|---|---|---|
| Pilot: speed, memory, does the loss fall | 1.5 | ₹65 |
| Main model, camera + sonar | 5-8 | ₹220-350 |
| Camera-only model, for a fair comparison | 5-8 | ₹220-350 |
| One retry | 5-8 | ₹220-350 |
| Storage and transfer | | ₹100 (ASSUMED) |
| **Total** | **16.5-25.5** | **about ₹800-1,200** |

The hours are scaled from the A100 figure, not measured on a 4090. The pilot replaces them with a measurement before the main run.
