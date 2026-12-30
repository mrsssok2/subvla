#!/usr/bin/env python3
"""lerobot-train (0.4.2) with four changes. ONLY for the rented box, never on the laptop (CLAUDE.md rule 4). Same arguments as lerobot-train, plus:

  --subvla.camera_only     the comparison model: its sonar picture is always black
  --subvla.still_random=P  this share of the samples gets a random "seconds without moving" (retraining 2026-12-30: the model relied on it too much). Default 0
1. Noise and missing sensors (config/vla.yaml, dropout) are made anew whenever a sample is read.
2. The model takes its sizes from our data. The base checkpoint's own list (6 actions) would cut our actions when flying.
3. LeRobot 0.4.2 looks for the padding mask under a wrong name ("actions_id_pad"), so padding is never masked. It gets both names here.
4. A continued run may come without the optimizer's state (small checkpoints, vla_run.py): then the optimizer starts afresh, step and learning rate go on.
Stops at once when the loss is not a number.
"""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core.vla_io import IMAGES, STATE, add_noise, drop_sensors  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402


class Sensors:
    """A LeRobotDataset whose samples get noise and missing sensors. Everything else is passed on."""
    def __init__(self, data, cfg, camera_only, still_random=0.0):
        self.data, self.cfg, self.camera_only, self.still_random, self.rng, self.worker = data, cfg, camera_only, still_random, None, None

    def __getattr__(self, name):
        if name == "data":                      # while being unpickled in a loader process
            raise AttributeError(name)
        return getattr(self.data, name)

    def __len__(self):
        return len(self.data)

    def __getitem__(self, i):
        import torch
        info = torch.utils.data.get_worker_info()
        if self.rng is None or self.worker != (info.id if info else None):          # each loader process needs its own random numbers
            self.worker = info.id if info else None
            self.rng = np.random.default_rng(torch.initial_seed() % 2**63)
        x = dict(self.data[i])
        img = {n: x[k].numpy().transpose(1, 2, 0) for n, k in IMAGES.items()}
        if self.cfg["noise"]:
            img = {n: add_noise(n, v, self.rng) for n, v in img.items()}
        img, _ = drop_sensors(img, self.cfg["dropout"], self.rng, self.camera_only)
        for n, k in IMAGES.items():
            x[k] = torch.from_numpy(np.ascontiguousarray(img[n].transpose(2, 0, 1))).float()
        if self.still_random and self.rng.random() < self.still_random:
            x["observation.state"] = x["observation.state"].clone()
            x["observation.state"][..., STATE.index("still")] = float(self.rng.uniform(0, 5))
        x["actions_id_pad"] = x["action_is_pad"]
        return x


def patch(train, camera_only, still_random=0.0):
    """Changes the module lerobot.scripts.lerobot_train."""
    make_dataset, make_policy, processors, update = train.make_dataset, train.make_policy, train.make_pre_post_processors, train.update_policy

    def policy(cfg, ds_meta, **kw):
        cfg.input_features, cfg.output_features = None, None
        return make_policy(cfg=cfg, ds_meta=ds_meta, **kw)

    def pre_post(*a, **kw):
        pre, post = processors(*a, **kw)

        def with_mask(batch):                   # LeRobot's processing keeps only keys it knows
            out = pre(batch)
            out["actions_id_pad"] = batch["actions_id_pad"].to(out["action"].device)
            return out
        for name in ("save_pretrained", "steps", "reset"):
            setattr(with_mask, name, getattr(pre, name))
        return with_mask, post

    def checked(tracker, *a, **kw):
        tracker, out = update(tracker, *a, **kw)
        if not np.isfinite(tracker.loss.val):
            raise SystemExit("STOP: the loss is not a number")
        return tracker, out
    load_state = train.load_training_state

    def state(checkpoint, optimizer, scheduler):
        d = Path(checkpoint) / "training_state"
        if (d / "optimizer_state.safetensors").exists():
            return load_state(checkpoint, optimizer, scheduler)
        from lerobot.optim.schedulers import load_scheduler_state
        from lerobot.utils.random_utils import load_rng_state
        from lerobot.utils.train_utils import load_training_step
        load_rng_state(d)
        return load_training_step(d), optimizer, load_scheduler_state(scheduler, d) if scheduler is not None else None
    train.load_training_state = state
    train.make_dataset = lambda cfg: Sensors(make_dataset(cfg), load_config(), camera_only, still_random)
    train.make_policy, train.make_pre_post_processors, train.update_policy = policy, pre_post, checked


def main():
    camera_only = "--subvla.camera_only" in sys.argv
    still = next((float(x.split("=", 1)[1]) for x in sys.argv if x.startswith("--subvla.still_random=")), 0.0)
    sys.argv = [x for x in sys.argv if not x.startswith("--subvla.")]
    import lerobot
    if lerobot.__version__ != load_config()["train"]["lerobot"]:
        raise SystemExit(f"LeRobot {lerobot.__version__}: this script was written and checked for {load_config()['train']['lerobot']}")
    import torch
    if not torch.cuda.is_available():
        raise SystemExit("no GPU: training runs only on the rented box")
    from lerobot.scripts import lerobot_train
    patch(lerobot_train, camera_only, still)
    lerobot_train.main()


if __name__ == "__main__":
    main()
