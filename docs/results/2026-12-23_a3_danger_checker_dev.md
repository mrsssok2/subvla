# A3 danger checker, development results (2026-12-23)
CPU only, on made-up scenes. **Not Gazebo, not TetherDyn, not the exam.** All settings in `config/checker.yaml` are ASSUMED until run R1.

| Test | Result | n |
|---|---|---|
| Diver, hit, depth against a separate slow reference (`tests/reference.py`) | 111 of 111 dangerous plans caught, 50 of them diver dangers | 600 random scenes |
| Same, safe plans wrongly rejected | 32 of 383 (8.4 %) | |
| Tight tether, checked with exact geometry | 100 of 100 caught | 400 random scenes |
| Loose tether wrongly rejected | 2 of 113 (1.8 %) | |
| Time for 8 plans of 5 s, large scene, 1 CPU thread | median 224 ms, slowest 244 ms | 20 calls |

Safe plans closer than 0.1 m to a limit are not counted, as in the exam brief. 89 tether scenes were left out because the loose tether
already lay on the far side of the post.

**Limits**
- Checker and vehicle reference share the same idea of how the ROV reacts (a simple delay). If Gazebo reacts differently, results drop.
- The 45 degree bend rule has only hand-made tests. The 50 N pull rule is replaced by "the tether is tight".
- Tether weight, stiffness and drag are ignored. Its shape at the start comes from the simulator; a real ROV would not know it.
- The checker needs true positions of pipes, posts and divers.

Repeat: `.venv/bin/python -m pytest -q -rP tests/test_danger.py`
