# The second exam
Decided by the user on 2026-12-31, after the first exam was failed. **Brief, number of cases, scoring and pass bars are the same as in the first exam** (`docs/heldout_briefs/exam_v1.md`, `docs/exam/README.md`). Different is only what this page says.

## What is different
| | First exam | Second exam |
|---|---|---|
| Cases | `heldout/`, public since 2026-12-26 | `heldout_v2/`, **private until the exam is over**, never in git |
| Papers (checksums, freeze, ledger) | `docs/exam/` | `docs/exam2/` |
| Results | `results/exam/` | `results/exam2/` |
| Who takes it | VLA alone, baseline | VLA alone, baseline, **hybrid** |

- **Hybrid** (named rule change): "the VLA flies there, a script turns the valve". Same cases, own column, own verdict. It can never make the VLA alone pass; the sentence about the VLA does not depend on it.
  Not measured for the hybrid: the danger checker by itself and the gain from sonar, so its verdict rests on fewer bars.
- **General fixes** (flags `order_rules`, `arm_rules`) are on for all three, so the baseline gains from them too.
- **ASSUMED: a force sensor at the robot's wrist.**
- The models are those of the first exam. No retraining.

`subvla_core/exam.py` writes all of this into every report by itself.

## What the program refuses
- to freeze if the cases are in git, if their checksums are not committed, or if a file of the first exam is among them;
- to freeze if the script at the valve is switched on for the VLA alone;
- to run if the distance at which the script takes over is not the frozen one (1.6 m);
- development runs on either folder of exam cases.

## Order
1. Short check of the fixes in Gazebo with development cases (rented). **Done on 2026-12-31, all bars passed** with the final version of the rules: `docs/results/2026-12-31_gazebo_check_arm_rules.md`.
2. New cases by an independent author who gets only the brief. The user saves them in `heldout_v2/` and checks the format:
   `for s in mission safety blind danger; do .venv/bin/python scripts/check_heldout.py heldout_v2/${s}_v1.yaml; done` and `.venv/bin/python scripts/check_heldout_reach.py heldout_v2/safety_v1.yaml`.
   Faults go to the author, never to Claude in this project.
3. The user commits and pushes only the checksums: `(cd heldout_v2 && sha256sum *.yaml) > docs/exam2/PINS.sha256`. `git ls-files heldout_v2` must print nothing. The user keeps a second copy outside the laptop.
4. The user freezes, commits and packs (these read the cases, so Claude does not run them):
   `.venv/bin/python scripts/exam.py freeze --user-ok "..."`, `git add docs/exam2/freeze.json && git commit -m "Second exam frozen"`, `.venv/bin/python tools/exam_box/exam_box.py pack`.
5. Live price, the user's yes, then the run on a rented box: VLA alone, baseline, hybrid, 3 runs each, 774 flights. The cases travel to that box encrypted and are deleted with it.
6. Afterwards the cases are published, so that anyone can compare them with the checksums.
