#!/usr/bin/env python3
"""The retraining on one rented Vast box, laptop side (docs/retrain/). Renting, upload, timer, copying home and deleting are those of tools/vast_compare/compare.py.

  retrain.py pack                             prepares the upload (free). Never heldout/, heldout_v2/, keys
  retrain.py offers                           credit, ports, live prices (free)
  retrain.py retrain --max-usd 3.20 [--machine N]       RENTS: corrections, training, first check, and the camera-only model if the check passed. Then deletes the box
  retrain.py resume | clean                   after a break | deletes our box
"""
import argparse
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tools/vast_compare")]
import compare as C  # noqa: E402

V, sha = C.V, C.sha
C.APPROVED_USD = None               # the approved rental (2026-12-30, at most $3.60) is done: $1.567. A new one needs a new yes. None: nothing can be rented
C.LABEL = V.LABEL = "subvla-retrain"
C.DISK = 100
C.QUERY = ("gpu_name=RTX_4090 num_gpus=1 verified=true rentable=true reliability>0.98 direct_port_count>=1 inet_down>300 inet_up>100 cuda_vers>=12.6 "
           "disk_space>=110 cpu_cores_effective>=12 cpu_ram>=45 cpu_ghz>=3.0")
C.GB_IN, C.GB_OUT = 14.0, 1.0
C.OUT, C.UP = ROOT / "results/retrain", ROOT / "results/retrain/upload"
C.MOST_H = 9
C.IDLE_S = 3600                     # the two models need up to half an hour to come home over a slow VPN
SEEDS = (1, 2, 3, 4251)
CODE = ("subvla_core", "scripts", "config", "ros2_ws", "third_party", "tools", "tests", "docs/retrain")


def pack():
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *CODE], capture_output=True, text=True, check=True).stdout.strip():
        raise V.Stop("code has changes that are not committed")
    up = C.UP
    up.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "-o", str(up / "code.tar"), "HEAD", "--", *CODE], check=True)
    with tarfile.open(up / "suites.tar", "w") as t:
        for s in SEEDS:
            t.add(ROOT / f"results/dev_suites/seed{s}", f"suites/seed{s}")
    with tarfile.open(up / "tokenizer.tar", "w") as t:
        t.add(ROOT / "models/smolvlm2_meta", "smolvlm2_meta")
    with tarfile.open(up / "old.tar", "w") as t:
        t.add(ROOT / "results/dataset/full", "full")
    for m in C.MODELS:
        (up / f"{m}.tar").unlink(missing_ok=True)
        os.link(ROOT / f"results/training/light/{m}.tar", up / f"{m}.tar")
    files = ["code.tar", "suites.tar", "tokenizer.tar", "old.tar", *(f"{m}.tar" for m in C.MODELS)]
    for f in files:
        with tarfile.open(up / f) as t:
            if bad := [n for n in t.getnames() if "heldout/" in n or "heldout_v2" in n or n.endswith("heldout") or "api_key" in n or "vast_key" in n]:
                raise V.Stop(f"must not be uploaded: {bad[:3]}")
    (up / "MANIFEST.json").write_text(json.dumps({"files": {f: sha(up / f) for f in files}, "models": {m: sha(ROOT / f"models/vla/{m}/pretrained_model/model.safetensors") for m in C.MODELS}}, indent=1))
    print({f: f"{(up / f).stat().st_size / 1e6:.1f} MB" for f in files})


def job(what):
    """As compare.job, with the old examples unpacked and another program at the end."""
    text = OLD_JOB(what)
    a, b = "tar -xf up/suites.tar -C up &&", f"python3 tools/vast_compare/box_run.py {what} --until"
    if text.count(a) != 1 or text.count(b) != 1:
        raise V.Stop("compare.py has changed: look at job()")
    return text.replace(a, a + " tar -xf up/old.tar -C up &&").replace(b, "python3 tools/retrain/box_retrain.py --until")


def follow(a, box, info):
    """Everything is home only when the checksums of the model files are right too."""
    if not OLD_FOLLOW(a, box, info):
        return False
    here = C.home(box.ident)
    tars = sorted((here / "light").glob("*.tar"))
    bad = [t.name for t in tars if not t.with_suffix(".sha").exists() or sha(t) != t.with_suffix(".sha").read_text().strip()]
    there = (box.do("ls /workspace/out/light/*.tar 2>/dev/null | wc -l") or "?").strip()
    print("models home:", [t.name for t in tars], "| damaged:", bad or "none", "| on the box:", there, flush=True)
    return not bad and there == str(len(tars))


OLD_JOB, OLD_FOLLOW = C.job, C.follow
C.job, C.follow = job, follow


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["pack", "offers", "retrain", "resume", "clean"])
    p.add_argument("--max-usd", type=float, default=0)
    p.add_argument("--machine", type=int, nargs="+")
    p.add_argument("--key", type=Path, default=ROOT / "results/tools/vast_key.pub")
    p.add_argument("--poll", type=float, default=10)
    p.add_argument("--every", type=float, default=60)
    a = p.parse_args()
    os.environ["PATH"] += f":{ROOT / 'results/tools/vast/bin'}"
    C.OUT.mkdir(parents=True, exist_ok=True)
    try:
        if a.what == "pack":
            return pack()
        if a.what == "offers":
            print("credit: $%.2f" % float(V.vast("show", "user").get("credit") or 0), "| high ports reachable:", V.network_ok())
            for o in sorted(V.vast("search", "offers", C.QUERY, "--storage", C.DISK, "-o", "dph"), key=lambda o: o["dph_total"])[:8]:
                t = C.GB_IN * float(o.get("inet_down_cost") or 0) + C.GB_OUT * float(o.get("inet_up_cost") or 0)
                print(f"machine {o['machine_id']}: ${o['dph_total']:.3f}/h + ${t:.2f} traffic, {o['cpu_name']}, {o['cpu_cores_effective']:.0f} threads, {o['cpu_ram'] / 1000:.0f} GB RAM, {o.get('geolocation')}, reliability {o['reliability2']:.3f}")
            return 0
        if a.what == "clean":
            print("deleted:", [(i, V.delete(i)) for i in V.ours(V.vast("show", "instances"))] or "nothing of ours was there")
            return 0
        return C.resume(a) if a.what == "resume" else C.rent(a)
    except V.Stop as e:
        print(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
