#!/usr/bin/env python3
"""Inside the paid box: measure the speed, wait for the laptop's decision, train, and pack a small checkpoint every few minutes. Started by vast_train.py.

Files, all in /workspace:  mini/ (12 demos, for the speed), full/ + full.READY (all demos), go.json (what to train and for how long),
subvla/runs/state.json (what is going on), subvla/runs/light/MODEL_STEP.tar + .sha (small checkpoints: only what differs from the public base model).
--rehearsal: a stand-in for the training program (scripts/rehearsal_train.py), no GPU, nothing is learned.
"""
import argparse
import json
import math
import shutil
import subprocess
import sys
import tarfile
import time
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.vla_box import MODELS, Box, Stop, losses, sha, speed  # noqa: E402

SMALL = ("optimizer_state.safetensors",)        # 0.4 to 0.8 GB, too slow to send home every 5 minutes. A continued run starts the optimizer afresh


def tensors(path):
    from safetensors import safe_open
    return safe_open(str(path), "pt")


def pack_light(checkpoint, base, out):
    """Everything of a LeRobot checkpoint except the optimizer, and of the weights only those that differ from the base model."""
    import torch
    from safetensors.torch import save_file
    model, tmp = checkpoint / "pretrained_model", out.with_suffix(".tmp")
    with tensors(model / "model.safetensors") as new, tensors(base) as old:
        known = set(old.keys())
        changed = {}
        for k in new.keys():
            v = new.get_tensor(k)
            same = k in known and old.get_slice(k).get_shape() == list(v.shape)
            if same:
                w = old.get_tensor(k)
                same = w.dtype == v.dtype and torch.equal(v, w)
            if not same:
                changed[k] = v
        keys = sorted(new.keys())
    part = out.with_suffix(".safetensors")
    save_file(changed, str(part))
    (out.parent / "keys.json").write_text(json.dumps(keys))
    with tarfile.open(tmp, "w") as t:
        t.add(part, "changed.safetensors")
        t.add(out.parent / "keys.json", "keys.json")
        for d in ("pretrained_model", "training_state"):
            for f in sorted((checkpoint / d).iterdir()):
                if f.name != "model.safetensors" and f.name not in SMALL:
                    t.add(f, f"{d}/{f.name}")
    part.unlink()
    out.with_suffix(".sha").write_text(sha(tmp))
    tmp.rename(out)


def unpack_light(tar, base, checkpoint):
    """The whole checkpoint again: base model + changed weights."""
    from safetensors.torch import save_file
    checkpoint.mkdir(parents=True)
    with tarfile.open(tar) as t:
        t.extractall(checkpoint, filter="data")
    keys = json.loads((checkpoint / "keys.json").read_text())
    with tensors(checkpoint / "changed.safetensors") as new, tensors(base) as old:
        mine = set(new.keys())
        save_file({k: (new if k in mine else old).get_tensor(k) for k in keys}, str(checkpoint / "pretrained_model/model.safetensors"), metadata={"format": "pt"})
    for f in ("keys.json", "changed.safetensors"):
        (checkpoint / f).unlink()


class Run(Box):
    def __init__(self, a, here=ROOT, clock=time.time):
        super().__init__(Namespace(model=MODELS[0], inr_per_hour=1.0, max_inr=1e6, pilot=True, steps=None), here, clock)
        self.args, self.state = a, {}
        self.light = self.runs / "light"
        self.light.mkdir(exist_ok=True)

    def say(self, **k):
        self.state |= k | {"at": round(self.clock())}
        tmp = self.runs / "state.tmp"
        tmp.write_text(json.dumps(self.state))
        tmp.rename(self.runs / "state.json")
        print("SUBVLA STATE", json.dumps(self.state), flush=True)

    def command(self, name, steps, data, **more):
        cmd = self.train_cmd(name, steps, **({"dataset.root": str(self.up / data)} | more))
        return [cmd[0], "scripts/rehearsal_train.py", *cmd[2:]] if self.args.rehearsal else cmd

    def base(self):
        if self.args.rehearsal:
            return self.runs / "base.safetensors"
        from huggingface_hub import hf_hub_download
        return Path(hf_hub_download(self.cfg["policy"], "model.safetensors"))

    def measure(self):
        if not self.args.rehearsal and not self.gpu_works():
            raise Stop("PyTorch finds no GPU")
        log = self.runs / "probe.log"
        self.must(self.command("probe", self.cfg["probe_steps"], "mini", log_freq=10, save_checkpoint="false"), log, "the probe run")
        seen = losses(log.read_text())
        if not seen or not all(map(math.isfinite, seen)):
            raise Stop("the loss is not a number")
        self.say(phase="measured", seconds_per_step=round(speed(log.read_text()), 3), gpu=self.info.get("gpu"), probe_loss=[seen[0], seen[-1]])

    def wait_for(self, name, minutes):
        end = self.clock() + minutes * 60
        while not (self.up / name).exists():
            if self.clock() > end:
                raise Stop(f"{name} did not come")
            time.sleep(2)

    def newest(self, model):
        """The newest complete checkpoint: LeRobot moves the link `last` only after everything is written."""
        last = self.runs / model / "checkpoints/last"
        return last.resolve() if last.exists() else None

    def tidy(self, model, base, sent):
        """Packs a new checkpoint and removes this box's older ones."""
        new = self.newest(model)
        if new is None or new.name == sent:
            return sent
        pack_light(new, base, self.light / f"{model}_{int(new.name):06d}.tar")
        for old in sorted(self.light.glob(f"{model}_*.tar"))[:-6]:           # 30 minutes: a slow download must be able to finish
            old.with_suffix(".sha").unlink()
            old.unlink()
        for old in new.parent.iterdir():
            if old.is_dir() and not old.is_symlink() and old.name < new.name:
                shutil.rmtree(old)
        log = losses((self.runs / f"train_{model}.log").read_text())
        self.say(model=model, step=int(new.name), loss=log[-1] if log else None)
        return new.name

    def train_one(self, model, go, end):
        steps, sent, base = go["steps"], None, self.base()
        self.a.model, self.cfg["steps"] = model, steps
        cmd = self.command(model, steps, "full", log_freq=50, save_freq=go["save_every"])
        back = self.up / f"resume_{model}.tar"
        if back.exists():
            tmp = self.runs / "back"
            unpack_light(back, base, tmp)
            step = json.loads((tmp / "training_state/training_step.json").read_text())["step"]
            home = self.runs / model / "checkpoints"
            home.mkdir(parents=True)
            tmp.rename(home / f"{step:06d}")
            (home / "last").symlink_to(f"{step:06d}")
            sent = f"{step:06d}"
            if step >= steps:
                pack_light(home / sent, base, self.light / f"{model}_{step:06d}.tar")
                return
            cmd = [cmd[0], cmd[1], f"--config_path={home / 'last/pretrained_model/train_config.json'}", "--resume=true", *[c for c in cmd if c.startswith("--subvla")]]
        self.say(phase="training", model=model, steps=steps)
        with open(self.runs / f"train_{model}.log", "a") as f:
            p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=self.here)
            try:
                while p.poll() is None:
                    if self.clock() > end:
                        raise Stop("the time for training is over")
                    sent = self.tidy(model, base, sent)
                    time.sleep(2)
            finally:
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(60)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
                sent = self.tidy(model, base, sent)
        if p.returncode or sent is None or int(sent) != steps:
            raise Stop(f"training {model} ended with code {p.returncode} at step {sent}")

    def go(self):
        try:
            self.say(phase="installing")
            self.check()
            self.say(phase="measuring")
            self.measure()
            self.wait_for("go.json", 20)
            go = json.loads((self.up / "go.json").read_text())
            end = self.clock() + go["hours"] * 3600
            self.wait_for("full.READY", 90)
            for model in go["models"]:
                self.train_one(model, go, end)
                self.say(finished=[*self.state.get("finished", []), model])
            self.say(phase="done")
            return 0
        except Stop as e:
            self.say(phase="stopped", why=str(e))
        except BaseException as e:
            self.say(phase="stopped", why=type(e).__name__)
            raise
        return 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rehearsal", action="store_true")
    sys.exit(Run(p.parse_args()).go())
