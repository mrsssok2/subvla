#!/usr/bin/env python3
"""Stand-in for vla_train.py in rehearsals: same arguments, same files, no learning, no GPU. Writes random numbers as "weights"."""
import json
import sys
import time
from pathlib import Path

import torch
from safetensors.torch import load_file, save_file

a = dict(x[2:].split("=", 1) for x in sys.argv[1:] if "=" in x)
runs = Path(__file__).resolve().parents[1] / "runs"
base = {f"frozen.{i}": torch.full((500, 500), float(i), dtype=torch.bfloat16) for i in range(4)} | {"expert.w": torch.zeros(300, 300, dtype=torch.bfloat16)}
if not (runs / "base.safetensors").exists():
    save_file(base, str(runs / "base.safetensors"))
step = 0
if a.get("resume") == "true":
    here = Path(a["config_path"]).resolve().parents[1]
    base, step = load_file(str(here / "pretrained_model/model.safetensors")), json.loads((here / "training_state/training_step.json").read_text())["step"]
    a = json.loads(Path(a["config_path"]).read_text()) | {"resumed": step}
    print("continued at step", step)
out, steps, save, log = Path(a["output_dir"]), int(a["steps"]), int(a.get("save_freq", 10**9)), int(a["log_freq"])
while step < steps:
    step += 1
    time.sleep(0.01)
    if step % log == 0:
        print(f"INFO step:{step} loss:{1 / step:.3f} updt_s:0.010 data_s:0.001", flush=True)
    if a.get("save_checkpoint") != "false" and (step % save == 0 or step == steps):
        d = out / f"checkpoints/{step:06d}"
        (d / "pretrained_model").mkdir(parents=True)
        (d / "training_state").mkdir()
        save_file(base | {"expert.w": torch.full((300, 300), float(step), dtype=torch.bfloat16)}, str(d / "pretrained_model/model.safetensors"))
        (d / "pretrained_model/train_config.json").write_text(json.dumps(a))
        (d / "training_state/optimizer_state.safetensors").write_bytes(b"x" * 1000)
        (d / "training_state/training_step.json").write_text(json.dumps({"step": step}))
        new = out / "checkpoints/new"
        new.symlink_to(d.name)
        new.rename(out / "checkpoints/last")
print("End of training")
