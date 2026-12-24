# Files copied from elsewhere
| File here | From | Commit | Licence | Changes |
|---|---|---|---|---|
| `scripts/gpu_lock.sh` | `~/projects/skyfetch/scripts/gpu_lock.sh` | b7f09c0 | own project | none (must stay identical) |
| `subvla_core/flags.py` | `~/projects/vendbot/vendbot_core/flags.py` | 187d4c6 | own project | names |
| `third_party/tetherdyn/` (Rust source and the built `libtetherdyn.so`) | TetherDyn v1.2.0 on GitHub, web | 3e434868dda0debfa5ca258e55818d994bf312c9 | Apache 2.0 | added `tether_create_shape` (lib.rs) and `Cable::with_shape` (cable.rs): start from a given shape. Rebuild: `scripts/build_tetherdyn.sh`. Its own Rust tests were not run here (no linker on this machine) |
| Mass and quadratic drag in `subvla_core/rov.py` (numbers only) | `blue` on GitHub, branch jazzy, web | 03dfe07 | MIT | none |
