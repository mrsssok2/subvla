# The VLA pipeline and spoken orders (block A6)

Status 2026-12-24: written and tested **offline only**. No model is trained. Nothing here has run in Gazebo or on a GPU.
Settings: `config/vla.yaml`, `config/speech.yaml`. Flags: `vla`, `spoken_input` (both off).

## From an order to motion
1. A spoken order is read aloud by Piper and understood by Whisper (CPU). The robot gets only what was understood, after the audio plus the
   measured time for understanding. The exam text is never printed or saved.
2. The same parser as for the baseline splits the order into steps.
3. For one step at a time, the VLA gets three pictures, a short text ("close valve 3") and 22 numbers (`STATE` in `subvla_core/vla_io.py`).
4. It answers with 4 candidate plans of 10 s (13 numbers per 0.2 s, `ACTION`). A new request goes out every 0.4 s.
5. The danger checker takes the first safe plan, then slower versions. None is safe for 4 s: hold and ask. The safety layer comes last.

**What code does and what the VLA does.** The VLA decides all motion of robot and arm, when it is done, when to ask, and where a leak is.
Code gives it the next place on the map (a point 1 m ahead on the pipe, or the valve's place on the map) and checks what it claims:
- "done" at a valve counts only after the closed jaws turned at least 80 degrees with something between them;
- "done" on a pipe counts from 93 % of the length; at 98.5 % code ends the step by itself;
- a leak is reported at the place the VLA points to; its name comes from the nearest flange on the map;
- unusable output or a step that takes too long: hold and ask.

This help is part of the result and must be said with it: the VLA does not plan the route.

## Training data
- `scripts/vla_record.py motion`: the teacher flies random situations from the brief's ranges (`demo_cases.py`), 200 per skill, no pictures.
  It uses a part only when it is within 2.4 m, so it never acts on something the VLA cannot perceive. In about 15 % of the valve and leak
  demos the map is wrong and the teacher asks. Half of the demos get small pushes; the label stays the teacher's correction.
- `scripts/vla_record.py pictures`: the simulator is put back to every recorded moment and takes the pictures, without noise.
- `scripts/vla_to_lerobot.py`: LeRobot dataset. Unusable values stop it, and tiny spreads are lifted.
- Training adds camera noise and sonar speckle anew for every sample. The cameras go dark in 25 % and the sonar in 15 % of the samples, never both.
  Example: with dark cameras the only way to a low error is to use the sonar.
- The camera-only comparison model is trained the same way, but its sonar picture is always black.

## Training on Vast (each step needs the user's OK with the live price)
`scripts/vla_box.py`: `pack` on the laptop (never contains `heldout/`), `box` on the rented machine, `unpack` on the laptop. The box script checks everything,
runs 100 probe steps, projects the cost and refuses if it is over the rupee limit. During training it stops itself at the limit and still packs
the newest checkpoint. The time counts from its first start on the box, so rent before that (upload) comes on top.

## Traps in LeRobot 0.4.2 that are handled
| Trap | What we do |
|---|---|
| The base model's settings list 6 actions; longer plans are cut when flying | Sizes come from our data; the server refuses another size |
| Its loss looks for the padding mask under a wrong name, so padding is never masked | The mask gets that name too; demos end with 3 s of "finished, hold still" |
| A column that never changes explodes in the normalisation | Spread is at least 0.02 |
| Values that are not numbers spoil the whole training | Checked when recording, converting, and at every training step |

## Checked so far (2026-12-24, offline)
See `docs/results/2026-12-24_a6_vla_pipeline_offline.md`.

## Not known yet
- Whether the VLA learns the task at all, and how fast it answers with three pictures and 4 plans on the RTX 4050. The simulation assumes 0.2 s.
- `GazeboSim.show()` (putting Gazebo back to a recorded moment) has never run. If it fails, pictures are taken while the teacher flies.
- Whisper on the CPU needs 5 to 14 s per order. In the exam that counts against the 180 s.
- The spoken voice is one clean computer voice without noise.
