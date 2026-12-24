#!/usr/bin/env python3
"""Training on a rented Vast box, with a hard rupee limit.

  laptop: vla_box.py pack DEMOS [--unity]             -> results/upload/subvla_upload.tar + sha256 and the command for the box
  box:    python3 scripts/vla_box.py box --model camera_sonar --inr-per-hour 44 --max-inr 350 [--pilot]
          check, convert, 100 probe steps, projected cost (over the limit: refuses), train, pack the results. Same command again = continue.
          --unity (needs the flag unity_images): a share of the training demos uses the camera pictures from Unity (config/vla.yaml, unity_share)
          --pilot: stops after the probe steps and the cost projection.
  laptop: vla_box.py unpack RESULTS.tar SHA256        -> models/vla/<model>/
Every step needs the user's OK with the live price first (CLAUDE.md rule 4). The box must be DELETED by hand afterwards: storage keeps costing.
The idea of pack / box / unpack is from gurdy4 scripts/vla_vast.sh (docs/provenance.md).
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core.flags import flag  # noqa: E402
from subvla_core.unity_scene import use_unity  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402

CODE = ("subvla_core", "scripts", "config")     # never heldout/, docs or results
MODELS = ("camera_sonar", "camera_only")
BUDGET = 300                                    # rupees for everything (user 2026-12-24)
PACK_H = 0.15                                   # time kept free for saving and packing the results


class Stop(Exception):
    """A clear reason to stop."""


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while part := f.read(1 << 22):
            h.update(part)
    return h.hexdigest()


# ---- laptop
def pack(demos, out, dry=False, unity=False, limit=None):
    """limit: only this many training demos and 2 for validation, for the speed test. Never for a real training."""
    if unity and not flag("unity_images"):
        raise Stop("the flag unity_images is off")
    if (demos / "simulator.txt").read_text() != "gazebo" and not dry:
        raise Stop("these are toy demos: not for training")
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *CODE], capture_output=True, text=True, check=True).stdout.strip() and not dry:
        raise Stop("code has changes that are not committed")
    lists = {k: (demos / f"{k}.txt").read_text().split()[:limit and (limit if k == "train" else 2)] for k in ("train", "val")}
    names = [n for k in lists for n in lists[k]]
    if not names:
        raise Stop("no demos with pictures")
    looks = [n for n in lists["train"] if use_unity(n, load_config()["train"]["unity_share"])] if unity else []
    if unity and (not looks or not all((demos / "demos" / n / "pictures_unity.zip").exists() for n in looks)):
        raise Stop("Unity pictures are missing: scripts/run_unity.sh --demos ...")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "-o", str(out / "code.tar"), "HEAD", "--", *CODE], check=True)
    with tarfile.open(out / "demos.tar", "w") as t:
        for k in lists:
            (out / f"{k}.txt").write_text("".join(f"{n}\n" for n in lists[k]))
            t.add(out / f"{k}.txt", f"{k}.txt")
        for k in ("simulator.txt", "SUMMARY.md"):
            t.add(demos / k, k)
        for n in names:
            for f in ("demo.json.gz", "pictures.zip"):
                t.add(demos / "demos" / n / f, f"demos/{n}/{f}")
        for n in looks:
            t.add(demos / "demos" / n / "pictures_unity.zip", f"demos/{n}/pictures_unity.zip")
        if looks:
            (out / "unity.txt").write_text("".join(f"{n}\n" for n in looks))
            t.add(out / "unity.txt", "unity.txt")
    (out / "MANIFEST.json").write_text(json.dumps({f: sha(out / f) for f in ("code.tar", "demos.tar")}))
    big = out / "subvla_upload.tar"
    with tarfile.open(big, "w") as t:
        for f in ("MANIFEST.json", "code.tar", "demos.tar"):
            t.add(out / f, f)
    for f in ("code.tar", "demos.tar"):
        (out / f).unlink()
    print(f"{big} ({big.stat().st_size / 1e9:.2f} GB, {len(names)} demos, {len(looks)} with camera pictures from Unity)\nsha256 {sha(big)}\n\nOn the box, in /workspace:\n"
          f"  echo '{sha(big)}  subvla_upload.tar' | sha256sum -c && tar -xf subvla_upload.tar && mkdir -p subvla && tar -xf code.tar -C subvla && cd subvla\n"
          "  python3 scripts/vla_box.py box --model camera_sonar --inr-per-hour PRICE --max-inr LIMIT --pilot")
    return big


def unpack(tar, want, models):
    if sha(tar) != want:
        raise Stop("sha256 does not match: nothing unpacked")
    with tarfile.open(tar) as t:
        kind = json.loads(t.extractfile("summary.json").read())["model"]
        members = t.getmembers()
        if kind not in MODELS or any(not m.isfile() or m.name.startswith("/") or ".." in Path(m.name).parts for m in members):
            raise Stop("unexpected content: nothing unpacked")
        to = models / kind
        if to.exists():
            raise Stop(f"{to} exists already: look at it and move it away first")
        t.extractall(to, filter="data")
    print(f"unpacked. For config/exam.yaml, models:\n  {kind}: {(to / 'pretrained_model').relative_to(ROOT) if to.is_relative_to(ROOT) else to / 'pretrained_model'}")


# ---- box
def speed(log):
    """Seconds per step from LeRobot's own log: the median of the later lines, so loading the model does not count."""
    v = [float(a) + float(b) for a, b in re.findall(r"updt_s:([\d.]+) data_s:([\d.]+)", log)]
    if len(v) < 3 or not all(map(math.isfinite, v)):
        raise Stop("the probe run gave no speed")
    return sorted(v[len(v) // 3:])[len(v[len(v) // 3:]) // 2]


def losses(log):
    return [float(x) for x in re.findall(r"loss:([\d.]+|nan|inf)", log)]


class Box:
    def __init__(self, a, here=ROOT, clock=time.time):
        self.a, self.here, self.clock, self.cfg = a, here, clock, dict(load_config()["train"])
        self.cfg["steps"] = getattr(a, "steps", None) or self.cfg["steps"]
        self.up, self.runs, self.data = here.parent, here / "runs", here.parent / "demos_unpacked"
        self.runs.mkdir(exist_ok=True)
        start = self.runs / "started.json"      # the money counts from the first start on this box, also after a restart
        if not start.exists():
            start.write_text(json.dumps(clock()))
        self.t0 = json.loads(start.read_text())
        self.info = {"model": a.model, "steps": self.cfg["steps"], "result": "NOT COMPLETE", "inr_per_hour": a.inr_per_hour, "max_inr": a.max_inr}

    def spent(self):
        return (self.clock() - self.t0) / 3600 * self.a.inr_per_hour

    def hours_left(self):
        return (self.a.max_inr - self.spent()) / self.a.inr_per_hour - (0 if self.a.pilot else PACK_H)        # a pilot leaves nothing to pack

    def run(self, cmd, log, hours=None):
        """Runs a program, output into a file. Ends it (only this one) when the money is used up. Returns (exit code, cut off)."""
        limit = self.hours_left() if hours is None else min(hours, self.hours_left())
        if limit <= 0:
            raise Stop("the rupee limit is reached")
        with open(log, "a") as f:
            p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=self.here)
            try:
                return p.wait(limit * 3600), False
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(60)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
                return p.returncode, True
            except BaseException:
                p.terminate()
                raise

    def must(self, cmd, log, what):
        code, cut = self.run(cmd, log)
        if code or cut:
            raise Stop(f"{what} failed (see {log.name})" if not cut else "the rupee limit is reached")

    def check(self):
        want = json.loads((self.up / "MANIFEST.json").read_text())
        for f, h in want.items():
            if sha(self.up / f) != h:
                raise Stop(f"{f} is damaged")
        out = shutil.which("nvidia-smi") and subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.splitlines()
        if not out or int(out[0].split(",")[1]) < 20000:
            raise Stop(f"needs a GPU with at least 20 GB, found: {out or 'none'}")
        if shutil.disk_usage(self.here).free < 30e9:
            raise Stop("less than 30 GB disk free")
        self.info["gpu"] = out[0]
        test = f"import lerobot, sys; sys.exit(lerobot.__version__ != '{self.cfg['lerobot']}')"
        if subprocess.run([sys.executable, "-c", test], capture_output=True).returncode:
            if not shutil.which("gcc"):         # LeRobot needs pynput, that needs evdev, and evdev exists only as source code (SV-INC-2026-12-24-27)
                self.must(["bash", "-c", "apt-get update -qq && apt-get install -y -qq --no-install-recommends gcc libc6-dev"], self.runs / "install.log", "installing the compiler")
            self.must([sys.executable, "-m", "pip", "install", "-q", f"lerobot[smolvla]=={self.cfg['lerobot']}"], self.runs / "install.log", "installing LeRobot")
        self.reader = "torchcodec" if subprocess.run([sys.executable, "-c", "import torchcodec"], capture_output=True).returncode == 0 else "pyav"

    def convert(self):
        done = self.runs / "dataset.DONE"
        if done.exists():
            return
        shutil.rmtree(self.data, ignore_errors=True)
        with tarfile.open(self.up / "demos.tar") as t:
            t.extractall(self.data, filter="data")
        cmd = [sys.executable, "scripts/vla_to_lerobot.py", "--demos", str(self.data / "demos"), "--list", str(self.data / "train.txt"),
               *(["--unity", str(self.data / "unity.txt")] if (self.data / "unity.txt").exists() else []), "--out"]
        flags = []
        shutil.rmtree(self.runs / "try", ignore_errors=True)
        if self.run([*cmd, str(self.runs / "try"), "--limit", "2"], self.runs / "convert_try.log")[0]:
            flags = ["--images"]                # no video encoder here
        shutil.rmtree(self.runs / "dataset", ignore_errors=True)
        self.must([*cmd, str(self.runs / "dataset"), *flags], self.runs / "convert.log", "converting")
        done.write_text((self.runs / "convert.log").read_text().strip().splitlines()[-1])

    def train_cmd(self, name, steps, **more):
        c = self.cfg
        args = {"policy.path": c["policy"], "policy.push_to_hub": "false", "policy.device": "cuda", "policy.scheduler_decay_steps": c["steps"], "dataset.repo_id": "subvla/demos",
                "dataset.root": str(self.runs / "dataset"), "dataset.video_backend": self.reader, "batch_size": c["batch"], "num_workers": 8, "steps": steps, "wandb.enable": "false",
                "output_dir": str(self.runs / name), "job_name": name, **more}
        return [sys.executable, "scripts/vla_train.py", *(f"--{k}={v}" for k, v in args.items()), *(["--subvla.camera_only"] if self.a.model == "camera_only" else [])]

    def gpu_works(self):
        return subprocess.run([sys.executable, "-c", "import sys, torch; sys.exit(not torch.cuda.is_available())"], capture_output=True).returncode == 0

    def probe(self):
        if not self.gpu_works():                # LeRobot would go on with the processor, slowly, while the box costs money
            raise Stop("PyTorch finds no GPU")
        log = self.runs / f"probe_{self.a.model}.log"
        if not log.exists() or len(losses(log.read_text())) < 5:
            log.unlink(missing_ok=True)
            shutil.rmtree(self.runs / "probe", ignore_errors=True)
            self.must(self.train_cmd("probe", self.cfg["probe_steps"], log_freq=10, save_checkpoint="false"), log, "the probe run")
        s, seen = speed(log.read_text()), losses(log.read_text())
        if not all(map(math.isfinite, seen)):
            raise Stop("the loss is not a number")
        hours = s * self.cfg["steps"] / 3600 * 1.05
        cost = self.spent() + (hours + PACK_H) * self.a.inr_per_hour
        self.info |= {"seconds_per_step": round(s, 3), "projected_hours": round(hours, 2), "projected_total_inr": round(cost), "probe_loss": [seen[0], seen[-1]]}
        self.info["steps_that_fit"] = {f"{n} model{'s' * (n > 1)}": self.fit(s, n) for n in (1, 2)}
        return cost

    def fit(self, seconds, models):
        """Steps per model, in thousands rounded down, that the rest of the limit pays for if this many models are trained on this box."""
        hours = (self.a.max_inr - self.spent()) / self.a.inr_per_hour - models * PACK_H
        return max(0, int(hours * 3600 / (seconds * 1.05) / models // 1000 * 1000))

    def train(self):
        name = self.a.model
        last = self.runs / name / "checkpoints/last/pretrained_model"
        if last.exists():
            cmd = [sys.executable, "scripts/vla_train.py", f"--config_path={last / 'train_config.json'}", "--resume=true",
                   *(["--subvla.camera_only"] if name == "camera_only" else [])]
        else:
            shutil.rmtree(self.runs / name, ignore_errors=True)
            cmd = self.train_cmd(name, self.cfg["steps"], log_freq=100, save_freq=self.cfg["save_every"])
        log = self.runs / f"train_{name}.log"
        code, cut = self.run(cmd, log)
        seen = losses(log.read_text())
        step = int((self.runs / name / "checkpoints/last").resolve().name) if last.exists() else 0
        self.info |= {"trained_steps": step, "loss_first_last": [seen[0], seen[-1]] if seen else None}
        if not last.exists():
            raise Stop("training left no checkpoint")
        self.info["result"] = "OK" if step == self.cfg["steps"] and not code else "PARTLY TRAINED" + (": rupee limit" if cut else f": exit code {code}")

    def write(self):
        i = self.info = self.info | {"spent_inr_by_time": round(self.spent()), "hours": round((self.clock() - self.t0) / 3600, 2)}
        (self.runs / "summary.json").write_text(json.dumps(i, indent=1))
        (self.runs / "SUMMARY.md").write_text(f"# Training {i['model']}: {i['result']}\n\n" + "".join(f"- {k}: {v}\n" for k, v in i.items())
                                              + "\n**DELETE THE BOX when the results are downloaded and checked. Storage keeps costing money.**\n")

    def results(self):
        out = self.runs / f"results_{self.a.model}.tar"
        with tarfile.open(out, "w") as t:
            t.add(self.runs / "summary.json", "summary.json")
            t.add(self.runs / "SUMMARY.md", "SUMMARY.md")
            for f in sorted(self.runs.glob("*.log")):
                t.add(f, f"logs/{f.name}")
            t.add(self.runs / "dataset/meta/stats.json", "stats.json")
            for f in sorted((self.runs / self.a.model / "checkpoints/last/pretrained_model").resolve().iterdir()):
                t.add(f, f"pretrained_model/{f.name}")
        print(f"\ndownload {out}\nsha256 {sha(out)}")

    def go(self):
        code = 1
        try:
            self.check()
            self.convert()
            cost = self.probe()
            print(f"projected: {self.info['projected_hours']} h, about Rs {cost:.0f} in total, limit Rs {self.a.max_inr:.0f}", flush=True)
            if self.a.pilot:
                self.info["result"], code = "PILOT OK, nothing trained yet", 0
            elif cost > self.a.max_inr:
                raise Stop(f"projected cost Rs {cost:.0f} is over the limit of Rs {self.a.max_inr:.0f}: not started")
            else:
                self.train()
                self.write()
                self.results()
                code = 0 if self.info["result"] == "OK" else 1
        except Stop as e:
            self.info["result"] = f"STOPPED: {e}"
        except BaseException as e:
            self.info["result"] = f"STOPPED: {type(e).__name__}"
            raise
        finally:
            self.write()
            print((self.runs / "SUMMARY.md").read_text(), flush=True)
        return code


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="what", required=True)
    q = s.add_parser("pack")
    q.add_argument("demos", type=Path)
    q.add_argument("--unity", action="store_true")
    q.add_argument("--limit", type=int, help="speed test: only this many training demos")
    q = s.add_parser("box")
    q.add_argument("--model", choices=MODELS, required=True)
    q.add_argument("--inr-per-hour", type=float, required=True)
    q.add_argument("--max-inr", type=float, required=True)
    q.add_argument("--pilot", action="store_true")
    q.add_argument("--steps", type=int, help="instead of the number in config/vla.yaml")
    q = s.add_parser("unpack")
    q.add_argument("tar", type=Path)
    q.add_argument("sha256")
    a = p.parse_args()
    try:
        if a.what == "pack":
            pack(a.demos, ROOT / ("results/upload_speed_test" if a.limit else "results/upload"), unity=a.unity, limit=a.limit)
        elif a.what == "unpack":
            unpack(a.tar, a.sha256, ROOT / "models/vla")
        else:
            if not (a.inr_per_hour > 0 and 0 < a.max_inr <= BUDGET):
                raise Stop(f"price and limit must be positive, and the limit at most the whole budget of Rs {BUDGET}")
            return Box(a).go()
    except Stop as e:
        print("STOP:", e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
