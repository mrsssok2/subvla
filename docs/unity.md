# Training pictures from Unity (block A7)

Status 2026-12-24: the self-test **passed in the real Unity** on its first run: 48 pictures, at worst 0.92 of 255 away from the offline camera (limit
3.0), 0.2 % of values far off (limit 5 %), 1.4 minutes including the first import. Flag: `unity_images` (off).

**Why:** a model that has seen only one kind of picture learns that look instead of the task. Example: if every training pipe has the same grey, a
slightly browner pipe can confuse it. So part of the demos get camera pictures with other light, dirt and drifting particles.
The exam always uses Gazebo's camera. The sonar picture always comes from Gazebo.

## How it works
1. `subvla_core/unity_scene.py` turns a recorded demo into a job: place, size and colour of everything at every moment, already in Unity's axes.
2. `unity/Assets/Editor/Render.cs` only places things and saves pictures. `Surface.shader` and `Water.cginc` draw the surface and the murky water.
3. `scripts/unity_render.py` starts Unity without a window, checks every picture and packs `pictures_unity.zip` next to Gazebo's `pictures.zip`.
4. `vla_box.py pack --unity` lets half of the training demos (`unity_share`, ASSUMED) use them. Demos for validation always use Gazebo's.

**Never random:** the water. Visibility and water colour are the demo's own, with the same formula as in the exam.
**Random per demo:** direction and strength of the light, moving net of light, dirt, small colour changes, up to 250 small particles.

We use Unity's built-in renderer, not URP as first planned: one own shader is enough and no package is needed. Unity calls it deprecated but
[supports it for all of 6.7 LTS](https://discussions.unity.com/t/render-pipelines-strategy-for-2026/1710004).

## Commands (Unity is a heavy run: only after the user says the machine is free)
| Step | Command |
|---|---|
| Offline check, no Unity start, 40 s | `.venv/bin/python scripts/check_unity.py` |
| First Unity run: 48 plain pictures against the offline camera | `scripts/run_unity.sh --self-test` |
| All demos, continues where it stopped | `scripts/run_unity.sh --demos DIR --hours 6` |
| Dry run without Unity, toy demos | `scripts/run_unity.sh --demos DIR --sim fake` |

The big run refuses to start until the self-test has passed with the same code. It ends itself at the time limit, and only its own Unity process.
Look at `DIR/unity/sheet.jpg` afterwards: Gazebo front, Unity front, Gazebo hand, Unity hand.

**Needed first from the user:** `work_dir` in `config/unity.yaml`, an own folder on the Windows disk (Unity cannot work inside WSL), and an
activated Unity licence (open Unity Hub once).

## Checked offline (2026-12-24)
| Check | Result | n |
|---|---|---|
| C# compiled with Unity's own compiler and libraries | no errors or warnings | 1 file |
| Formulas in `Water.cginc`, compiled with g++, against Python | largest difference 3e-6 | 1500 values |
| Job drawn by a stand-in with Unity's rules, against the offline camera | average difference below 0.5 of 255 | 24 pictures |
| The same against a real Gazebo picture from R1, arm included | 2.8 (front) and 2.9 (hand) of 255, camera noise included | 2 pictures |
| Likeness check, right pose against a wrong one | right 0.65 to 0.96, wrong at most 0.41; limit 0.5 | 96 each |

Two things were found by comparing with the R1 pictures, before any Unity run:
- Gazebo shows `curve(colour * (0.223 + 0.484 * facing the light))`, much brighter than our colour table for dark things. Unity now does the same.
- Surfaces closer than 3 cm to a camera show plain water, and surfaces seen from inside are invisible. Both as in Gazebo (the front camera sits inside the hull).

## Not known yet
- How long 600 demos take in Unity.
- The self-test shows flat colours only. The random look is judged by the likeness check and by eye (`sheet.jpg`).
- Whether Unity pictures help the VLA at all. Only a comparison would show it, and none is planned in the budget.
- The surfaces are plain shapes with dirt, not photo-real. That is variety, not realism.
