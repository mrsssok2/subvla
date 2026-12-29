#!/usr/bin/env bash
# On the rented box (image ros:jazzy-ros-base, Ubuntu 24.04): installs Gazebo and the model's libraries, and puts the two models together. Started by compare.py.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
W=/workspace; R=$W/subvla
say() { echo "SUBVLA $(date -u +%T) setup: $*"; }
say "Gazebo"
for i in 1 2 3; do apt-get update -qq && apt-get install -y -qq --no-install-recommends ros-jazzy-ros-gz python3-numpy python3-scipy python3-yaml python3-pil python3-pytest \
  python3-venv python3-dev build-essential libegl1 libgl1 libgl1-mesa-dri rsync procps > $W/apt.log 2>&1 && break; [ $i = 3 ] && { tail -20 $W/apt.log; exit 1; }; sleep 10; done
say "libraries of the model (LeRobot, PyTorch)"
[ -x $W/vla/bin/python ] || python3 -m venv $W/vla
$W/vla/bin/pip install -q uv
$W/vla/bin/uv pip install -q --python $W/vla/bin/python -r $R/tools/vast_compare/lock.txt
$W/vla/bin/python -c "import torch, lerobot; assert torch.cuda.is_available(), 'PyTorch finds no GPU'; print('SUBVLA', torch.__version__, lerobot.__version__, torch.cuda.get_device_name())"
say "models: public base + our changed weights, compared with the laptop's checksums"
cd $R && $W/vla/bin/python - <<'P'
import json, sys, tarfile
from pathlib import Path
sys.path.insert(0, ".")
from huggingface_hub import hf_hub_download
from scripts.vla_box import sha
from scripts.vla_run import unpack_light
W, want = Path("/workspace"), json.loads(Path("/workspace/up/MANIFEST.json").read_text())["models"]
base = Path(hf_hub_download("lerobot/smolvla_base", "model.safetensors"))
with tarfile.open(W / "up/tokenizer.tar") as t:
    t.extractall("models", filter="data")
for name, right in want.items():
    folder = Path("models/vla") / name
    if not folder.exists():
        unpack_light(W / f"up/{name}.tar", base, folder)
    if sha(folder / "pretrained_model/model.safetensors") != right:
        sys.exit(f"model {name} is not the one from the laptop")
    print("SUBVLA model", name, "is identical to the laptop's")
P
# NVIDIA's EGL (drawing without a screen). The driver files come from the host; only the small pointer file is sometimes missing
J=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
if ldconfig -p | grep -q libEGL_nvidia.so.0; then [ -f $J ] || { mkdir -p "$(dirname $J)"; echo '{"file_format_version":"1.0.0","ICD":{"library_path":"libEGL_nvidia.so.0"}}' > $J; }
else say "WARNING: the host gives no graphics driver, Gazebo will draw on the processor (slower)"; fi
dpkg-query -W 'ros-jazzy-gz-*' 'ros-jazzy-ros-gz*' > $W/out/versions.txt; $W/vla/bin/uv pip freeze --python $W/vla/bin/python >> $W/out/versions.txt 2>/dev/null
nvidia-smi --query-gpu=name,driver_version --format=csv,noheader >> $W/out/versions.txt; lscpu | grep 'Model name' >> $W/out/versions.txt
say "done"
