#!/usr/bin/env python3
"""Sends toy demos through the REAL LeRobot code: convert, read with noise and missing sensors, loss, save, serve, plan. CPU only, about 1 min.

  check_vla_image.py DEMOS     DEMOS: folder of a dry run (vla_record.py --sim toy) with pictures
The model is tiny and has random weights. No training step is done (CLAUDE.md rule 4): it proves that the parts fit, nothing about skill.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def inside():
    """Runs in the image."""
    import os
    import threading

    import numpy as np
    import torch
    from lerobot.configs.default import DatasetConfig
    from lerobot.configs.train import TrainPipelineConfig
    from lerobot.policies.smolvla.configuration_smolvla import SmolVLAConfig
    from lerobot.scripts import lerobot_train as T

    from scripts import vla_server, vla_train
    from subvla_core.vla_io import ACTION, IMAGES, SHAPES, STATE
    from subvla_core.vla_link import Client, serve
    torch.set_num_threads(4)
    work, tiny = Path("/tmp/work"), Path("/tmp/work/tiny")
    tiny.mkdir(parents=True)
    names = (Path("/demos/train.txt").read_text().split())[:2]
    (work / "two.txt").write_text("\n".join(names))
    (work / "unity.txt").write_text("\n".join(n for n in names[:1] if Path(f"/demos/demos/{n}/pictures_unity.zip").exists()))      # one of two, if there
    for kind in ("video", "image"):
        r = subprocess.run([sys.executable, "/repo/scripts/vla_to_lerobot.py", "--demos", "/demos/demos", "--list", str(work / "two.txt"), "--unity", str(work / "unity.txt"), "--out", str(work / kind),
                            *(["--images"] if kind == "image" else [])], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-3000:]
        print(f"convert to {kind}:", r.stdout.strip().splitlines()[-1], flush=True)
    for f in Path("/repo/models/smolvlm2_meta").iterdir():
        (tiny / f.name).write_bytes(f.read_bytes())
    c = json.loads((tiny / "config.json").read_text())
    c["text_config"].update(hidden_size=128, num_attention_heads=2, num_key_value_heads=1, intermediate_size=256, num_hidden_layers=2)
    c["vision_config"].update(hidden_size=64, num_attention_heads=2, num_hidden_layers=1, intermediate_size=128)
    (tiny / "config.json").write_text(json.dumps(c))

    policy_cfg = SmolVLAConfig(vlm_model_name=str(tiny), load_vlm_weights=False, num_vlm_layers=2, self_attn_every_n_layers=2, expert_width_multiplier=0.75,
                               device="cpu", push_to_hub=False, attention_mode="cross_attn")
    from lerobot.configs.types import FeatureType, PolicyFeature
    policy_cfg.output_features = {"action": PolicyFeature(FeatureType.ACTION, (6,))}            # as in smolvla_base: the wrapper must replace it
    cfg = TrainPipelineConfig(dataset=DatasetConfig(repo_id="subvla/demos", root=str(work / "video"), video_backend="pyav"), policy=policy_cfg)
    old_update, old_loss = T.update_policy, []
    T.update_policy = lambda tracker, *a, **kw: (tracker, None)
    vla_train.patch(T, camera_only=False)
    data = T.make_dataset(cfg)
    policy = T.make_policy(cfg=cfg.policy, ds_meta=data.meta, rename_map={})
    assert policy.config.output_features["action"].shape == (len(ACTION),) and policy.config.input_features["observation.state"].shape == (len(STATE),)
    pre, post = T.make_pre_post_processors(policy_cfg=cfg.policy, pretrained_path=None, dataset_stats=data.meta.stats)
    dark = [0, 0]
    loader = torch.utils.data.DataLoader(data, batch_size=8, shuffle=True, num_workers=2)
    for i, batch in enumerate(loader):
        front, son = batch[IMAGES["front"]], batch[IMAGES["sonar"]]
        dark[0] += int((front.flatten(1).max(1).values == 0).sum())
        dark[1] += int((son.flatten(1).max(1).values == 0).sum())
        if i == 0:
            first = batch
        if i == 5:
            break
    x = pre(first)
    assert x["actions_id_pad"].shape == (8, 50)
    with torch.no_grad():
        noise, when = torch.randn(8, 50, 32), torch.full((8,), 0.5)
        loss, _ = policy.forward(dict(x), noise=noise, time=when)
        x2 = dict(x, actions_id_pad=torch.ones(8, 50, dtype=torch.bool))
        masked, _ = policy.forward(x2, noise=noise, time=when)
    assert torch.isfinite(loss) and float(masked) == 0.0, (loss, masked)
    print(f"loss is a number ({float(loss):.2f}), the padding mask works, samples with dark camera / sonar: {dark} of 48", flush=True)
    class Tracker:
        class loss:
            val = float("nan")
    try:
        T.update_policy(Tracker())
        raise AssertionError("a loss that is not a number was accepted")
    except SystemExit:
        pass
    T.update_policy = old_update
    from lerobot.utils.logging_utils import AverageMeter, MetricsTracker
    m = MetricsTracker(8, 100, 2, {"loss": AverageMeter("loss", ":.3f")})
    m.loss = 0.5
    assert m.loss.val == 0.5
    out = work / "checkpoint"
    policy.save_pretrained(out)
    pre.save_pretrained(out)
    post.save_pretrained(out)

    smol = vla_server.Smol(str(out), str(tiny), "cpu", "fp32")
    sock, stop = "/tmp/work/s.sock", threading.Event()
    ready = threading.Event()
    threading.Thread(target=serve, args=(sock, vla_server.Server({"camera_sonar": smol})), kwargs={"ready": ready.set, "stop": stop.is_set}, daemon=True).start()
    assert ready.wait(10)
    client = Client(sock, "camera_sonar", 60)
    img = {n: np.random.default_rng(0).integers(0, 255, s, np.uint8) for n, s in SHAPES.items()}
    a, b = (client.plans("close valve 3", np.zeros(len(STATE)), img, 4, 0) for _ in range(2))
    assert a.shape == (4, 50, len(ACTION)) and np.isfinite(a).all() and np.array_equal(a, b) and np.abs(a[0] - a[1]).max() > 1e-4
    stats = json.loads((work / "video/meta/stats.json").read_text())["action"]
    print(f"served plans {a.shape}, same seed = same plans, 4 different candidates, spread {np.abs(a - np.array(stats['mean'])).max():.1f}", flush=True)
    stop.set()
    small_checkpoint(work, out, policy, cfg, T)
    print("ALL PARTS FIT", flush=True)
    os._exit(0)


def small_checkpoint(work, base, policy, cfg, T):
    """vla_run.py: a checkpoint without the frozen weights and the optimizer becomes a whole one again, and LeRobot can go on from it. No training step."""
    import torch
    from lerobot.utils.train_utils import save_checkpoint
    from safetensors.torch import load_file

    from scripts.vla_run import pack_light, unpack_light
    train = [p for p in policy.parameters() if p.requires_grad]
    with torch.no_grad():
        for p in train:
            p.add_(0.01)                        # changed by hand, not learned
    opt = policy.config.get_optimizer_preset().build(policy.get_optim_params())
    sched = policy.config.get_scheduler_preset().build(opt, 100)
    for _ in range(7):
        sched.step()
    (work / "light").mkdir()
    save_checkpoint(work / "000007", 7, cfg, policy, opt, sched)
    (work / "000007/training_state/optimizer_state.safetensors").touch()
    pack_light(work / "000007", base / "model.safetensors", work / "light/m_000007.tar")
    unpack_light(work / "light/m_000007.tar", base / "model.safetensors", work / "again")
    a, b = (load_file(str(work / d / "pretrained_model/model.safetensors")) for d in ("000007", "again"))
    assert a.keys() == b.keys() and all(torch.equal(a[k], b[k]) for k in a)
    assert not (work / "again/training_state/optimizer_state.safetensors").exists()
    opt2 = policy.config.get_optimizer_preset().build(policy.get_optim_params())
    step, _, sched2 = T.load_training_state(work / "again", opt2, policy.config.get_scheduler_preset().build(opt2, 100))
    assert step == 7 and sched2.last_epoch == 7
    big, small = ((work / f).stat().st_size for f in ("000007/pretrained_model/model.safetensors", "light/m_000007.tar"))
    share = sum(p.numel() for p in train) / sum(p.numel() for p in policy.parameters())
    print(f"small checkpoint: {small / big:.0%} of the whole one ({share:.0%} of the weights are trained), whole again without a difference, goes on at step {step}", flush=True)


def main():
    if sys.argv[1] == "--inside":
        return inside()
    from subvla_core.vla_pilot import load_config
    cmd = ["docker", "run", "--rm", "--network", "none", "--memory", "4g", "--cpus", "6", "--label", "project=subvla", "-v", f"{ROOT}:/repo:ro",
           "--mount", "type=tmpfs,destination=/repo/heldout", "-v", f"{Path(sys.argv[1]).resolve()}:/demos:ro", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HF_HUB_OFFLINE=1",
           "-e", "HF_HOME=/tmp/hf", "-e", "PYTHONPATH=/repo", "-w", "/tmp", "--entrypoint", "python3", load_config()["models"]["image"], "/repo/scripts/check_vla_image.py", "--inside"]
    return subprocess.run(cmd, timeout=600).returncode


if __name__ == "__main__":
    sys.exit(main())
