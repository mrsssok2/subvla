#!/usr/bin/env python3
"""Model server. Runs in the image gurdy3/vla:cuda (LeRobot 0.4.2), started by gazebo_backend.py. Speaks subvla_core/vla_link.py.

  vla_server.py --socket /out/vla.sock --tokenizer DIR --model camera_sonar=DIR [--model camera_only=DIR] [--device cpu --dtype fp32]
Adapted from gurdy4 scripts/vla_server.py (see docs/provenance.md): its three known traps are handled in Smol.__init__ and plans().
"""
import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core.vla_io import ACTION, IMAGES, SHAPES, STATE  # noqa: E402
from subvla_core.vla_link import serve  # noqa: E402


class Smol:
    """One checkpoint."""
    def __init__(self, folder, tokenizer, device, dtype):
        import torch
        from lerobot.configs.policies import PreTrainedConfig
        from lerobot.policies.factory import make_pre_post_processors
        from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy
        self.torch, self.device = torch, torch.device(device)
        self.dtype = torch.bfloat16 if dtype == "bf16" else torch.float32
        cfg = PreTrainedConfig.from_pretrained(folder)
        cfg.device, cfg.vlm_model_name, cfg.load_vlm_weights = device, str(tokenizer), False      # all weights are in the checkpoint; no network
        shape = tuple(cfg.output_features["action"].shape)
        if shape != (len(ACTION),):             # a 6-value checkpoint config would silently cut the plan (gurdy4 INC-2026-12-04-02)
            raise ValueError(f"the checkpoint gives {shape} actions, expected {len(ACTION)}")
        if set(cfg.image_features) != set(IMAGES.values()):
            raise ValueError("the checkpoint wants other pictures")
        self.cfg, self.policy = cfg, SmolVLAPolicy.from_pretrained(folder, config=cfg).to(self.device).to(self.dtype).eval()
        self.pre, self.post = make_pre_post_processors(cfg, pretrained_path=folder, preprocessor_overrides={
            "device_processor": {"device": device}, "tokenizer_processor": {"tokenizer_name": str(tokenizer)}})

    def plans(self, text, state, images, n, seed):
        torch = self.torch
        if state.shape != (len(STATE),) or not np.isfinite(state).all():
            raise ValueError("bad state")
        x = {"task": text, "observation.state": torch.from_numpy(state.copy())}
        for name, key in IMAGES.items():
            x[key] = torch.from_numpy(images[name].copy()).permute(2, 0, 1).float() / 255.0
        x = self.pre({k: v.unsqueeze(0) if torch.is_tensor(v) else v for k, v in x.items()})
        x = {k: v.expand(n, *v.shape[1:]) if torch.is_tensor(v) else v for k, v in x.items()}
        x = {k: v.to(self.dtype) if torch.is_tensor(v) and v.is_floating_point() else v for k, v in x.items()}
        noise = torch.randn((n, self.cfg.chunk_size, self.cfg.max_action_dim), generator=torch.Generator().manual_seed(seed)).to(self.device, self.dtype)
        with torch.inference_mode(), torch.autocast(self.device.type, dtype=self.dtype, enabled=self.dtype != torch.float32):
            self.policy.reset()
            out = self.policy.predict_action_chunk(x, noise=noise)
        return self.post(out.float()).float().cpu().numpy()


class Server:
    def __init__(self, models):
        self.models, self.names = models, set(models)

    def plans(self, model, text, state, images, n, seed):
        if not 1 <= n <= 16:
            raise ValueError("number of plans")
        return self.models[model].plans(text, state, images, n, seed)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--socket", required=True)
    p.add_argument("--tokenizer", required=True)
    p.add_argument("--model", action="append", required=True)
    p.add_argument("--device", default="cuda")
    p.add_argument("--dtype", choices=["bf16", "fp32"], default="bf16")
    a = p.parse_args()
    s = Server({k: Smol(d, a.tokenizer, a.device, a.dtype) for k, d in (m.split("=", 1) for m in a.model)})
    blank = {n: np.zeros(shape, np.uint8) for n, shape in SHAPES.items()}
    for name in s.names:                        # the first call is slow: do it before saying "ready"
        s.plans(name, "follow pipeline A", np.zeros(len(STATE), np.float32), blank, 4, 0)
    serve(a.socket, s, ready=lambda: Path(a.socket).with_name("vla.ready").write_text("ok"))


if __name__ == "__main__":
    main()
