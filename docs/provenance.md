# Files copied from elsewhere
| File here | From | Commit | Licence | Changes |
|---|---|---|---|---|
| `scripts/gpu_lock.sh` | `~/projects/skyfetch/scripts/gpu_lock.sh` | b7f09c0 | own project | none (must stay identical) |
| `subvla_core/flags.py` | `~/projects/vendbot/vendbot_core/flags.py` | 187d4c6 | own project | names |
| `third_party/tetherdyn/` (Rust source and the built `libtetherdyn.so`) | TetherDyn v1.2.0 on GitHub, web | 3e434868dda0debfa5ca258e55818d994bf312c9 | Apache 2.0 | added `tether_create_shape` (lib.rs) and `Cable::with_shape` (cable.rs): start from a given shape. Rebuild: `scripts/build_tetherdyn.sh`. Its own Rust tests were not run here (no linker on this machine) |
| Mass and quadratic drag in `subvla_core/rov.py` (numbers only) | `blue` on GitHub, branch jazzy, web | 03dfe07 | MIT | none |
| `scripts/vla_server.py`, `scripts/vla_to_lerobot.py`, idea of pack / box / unpack in `scripts/vla_box.py` | `~/projects/gurdy4` (worktree gurdy4-vlaeval2), `scripts/vla_server.py`, `vla_to_lerobot.py`, `vla_vast.sh` | a1a3b94 | own project | rewritten for three pictures, several plans, a Unix socket and a rupee limit |
| `models/smolvlm2_meta/` (word list and settings, no weights; not in git) | HuggingFaceTB/SmolVLM2-500M-Video-Instruct, web, 2026-12-24 | | Apache 2.0 | none |

Used in place, read-only, not copied: Docker images `gurdy3/vla:cuda` (LeRobot 0.4.2) and `gurdy2/voice:cpu`; Piper voice and Whisper model in
`~/p5_models` and `~/p5_piper312` (hashes in `config/speech.yaml`).
