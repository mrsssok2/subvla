#!/usr/bin/env python3
"""pack_model.py CHECKPOINT BASE|- TAR WHOLE: the small checkpoint for the way home (+ .sha), and the whole model for flying here, made from exactly that small one."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.vla_run import pack_light, unpack_light  # noqa: E402

if __name__ == "__main__":
    checkpoint, base, tar, whole = sys.argv[1:5]
    if base == "-":
        from huggingface_hub import hf_hub_download
        base = hf_hub_download("lerobot/smolvla_base", "model.safetensors")
    pack_light(Path(checkpoint), Path(base), Path(tar))
    unpack_light(Path(tar), Path(base), Path(whole))
    print("packed", tar)
