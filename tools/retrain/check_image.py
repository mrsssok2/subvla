#!/usr/bin/env python3
"""check_image.py CORRECTIONS: merges toy corrections with the REAL old examples through the real LeRobot code and loads the REAL trained model on top. CPU only, NO training step.

Shows that merging keeps the old frames and the old normalisation, that the random "seconds without moving" reaches the samples, and that the model fits the merged data
(its loss on old examples must be low; a wrong normalisation or lost weights would make it high).
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def inside():
    import numpy as np
    import torch
    from lerobot.configs.default import DatasetConfig
    from lerobot.configs.policies import PreTrainedConfig
    from lerobot.configs.train import TrainPipelineConfig
    from lerobot.scripts import lerobot_train as T
    sys.path.insert(0, "/repo")
    from scripts import vla_train
    from subvla_core.vla_io import STATE
    torch.set_num_threads(4)
    torch.manual_seed(0)
    work, old = Path("/tmp/work"), Path("/old")
    work.mkdir()
    names = sorted(p.name for p in Path("/demos").iterdir() if (p / "pictures.zip").exists())
    (work / "list.txt").write_text("\n".join(names))
    for cmd in (["scripts/vla_to_lerobot.py", "--demos", "/demos", "--list", work / "list.txt", "--out", work / "new"], ["tools/retrain/merge.py", old, work / "new", work / "both"]):
        r = subprocess.run([sys.executable, *(f"/repo/{c}" if i == 0 else str(c) for i, c in enumerate(cmd))], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-3000:]
        print(r.stdout.strip().splitlines()[-1], flush=True)
    assert (work / "both/meta/stats.json").read_bytes() == (old / "meta/stats.json").read_bytes()
    folder = "/repo/models/vla/camera_sonar_009500/pretrained_model"
    policy_cfg = PreTrainedConfig.from_pretrained(folder)
    policy_cfg.device, policy_cfg.vlm_model_name, policy_cfg.load_vlm_weights, policy_cfg.pretrained_path, policy_cfg.push_to_hub = "cpu", "/repo/models/smolvlm2_meta", False, folder, False
    cfg = TrainPipelineConfig(dataset=DatasetConfig(repo_id="subvla/demos", root=str(work / "both"), video_backend="pyav"), policy=policy_cfg)
    vla_train.patch(T, False, still_random=0.5)
    data = T.make_dataset(cfg)
    n, k = len(data), STATE.index("still")
    n_old = json.loads((old / "meta/info.json").read_text())["total_frames"]
    changed = [abs(float(data[i]["observation.state"][..., k]) - float(data.data[i]["observation.state"][..., k])) > 1e-6 for i in range(0, 1200, 30)]
    others = all(torch.equal(torch.cat([a[..., :k], a[..., k + 1:]], -1), torch.cat([b[..., :k], b[..., k + 1:]], -1)) for a, b in ((data[i]["observation.state"], data.data[i]["observation.state"]) for i in range(5)))
    assert 0.25 < np.mean(changed) < 0.75 and others
    # the raw merged data against the corrections themselves: order, numbers and pictures must belong together
    import gzip
    raw, at = data.data, n_old
    for name in names:
        d = json.loads(gzip.decompress((Path("/demos") / name / "demo.json.gz").read_bytes()))
        x, f = raw[at + 5], d["frames"][5]
        assert x["task"] == d["text"], (name, x["task"], d["text"])
        assert np.allclose(x["observation.state"].numpy().ravel(), f["state"], atol=1e-4) and np.allclose(x["action"][0].numpy(), f["action"], atol=1e-4), name
        from subvla_core.recorder import read_pictures
        want = read_pictures((Path("/demos") / name / "pictures.zip").read_bytes(), 5)["front"] / 255
        got = x["observation.images.camera1"].numpy().reshape(3, 192, 256).transpose(1, 2, 0)
        assert np.abs(want - got).mean() < 0.03, (name, np.abs(want - got).mean())
        at += len(d["frames"])
    assert at == n and raw[100]["task"].startswith(("follow", "find", "close"))
    print(f"all {len(names)} corrections: order, state, action and picture belong together", flush=True)
    print(f"{n} frames, {n - n_old} of them new; 'still' was random in {np.mean(changed):.0%} of 40 samples, nothing else changed", flush=True)
    policy = T.make_policy(cfg=cfg.policy, ds_meta=data.meta, rename_map={})
    pre, _ = T.make_pre_post_processors(policy_cfg=cfg.policy, pretrained_path=folder, dataset_stats=data.meta.stats,
                                        preprocessor_overrides={"device_processor": {"device": "cpu"}, "tokenizer_processor": {"tokenizer_name": "/repo/models/smolvlm2_meta"}})
    policy.eval()

    def loss(at):
        x = pre(torch.utils.data.default_collate([data[i] for i in at]))
        with torch.no_grad():
            return float(policy.forward(dict(x))[0])
    r = np.random.default_rng(0)
    a, b = loss([int(i) for i in r.integers(0, n_old, 6)]), loss([int(i) for i in r.integers(n_old, n, 6)])
    print(f"loss of the trained model: {a:.3f} on 6 old samples, {b:.3f} on 6 corrections (training ended at 0.03)", flush=True)
    assert a < 0.25, "the model does not fit the merged data: wrong normalisation or lost weights"
    print("MERGED DATA AND TRAINED MODEL FIT", flush=True)


def main():
    if sys.argv[1] == "--inside":
        return inside()
    return subprocess.run(["docker", "run", "--rm", "--network", "none", "--memory", "6g", "--cpus", "4", "--label", "project=subvla", "-v", f"{ROOT}:/repo:ro", "--mount", "type=tmpfs,destination=/repo/heldout",
                           "-v", f"{Path(sys.argv[1]).resolve()}:/demos:ro", "-v", f"{ROOT / 'results/dataset/full'}:/old:ro", "-v", f"{(ROOT / 'models').resolve()}:/repo/models:ro", "-e", "PYTHONDONTWRITEBYTECODE=1",
                           "-e", "HF_HUB_OFFLINE=1", "-e", "HF_HOME=/tmp/hf", "-e", "PYTHONPATH=/repo", "-w", "/tmp", "--entrypoint", "python3", "gurdy3/vla:cuda", "/repo/tools/retrain/check_image.py", "--inside"], timeout=900).returncode


if __name__ == "__main__":
    sys.exit(main())
