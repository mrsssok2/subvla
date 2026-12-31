#!/usr/bin/env python3
"""Quick check of the hybrid demo on one rented Vast box, laptop side. Renting, timer, upload, copying home and deleting are those of tools/vast_compare/compare.py.

  hybrid.py pack | offers                          free
  hybrid.py check --max-usd 0.90 [--machine N]     RENTS: 20 old valve cases, 3 variants and the baseline, then deletes the box
  hybrid.py resume | clean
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
C.APPROVED_USD = None               # the approved rental (2026-12-31, at most $0.80) is done: $0.414. A new one needs a new yes. None: nothing can be rented
C.LABEL = V.LABEL = "subvla-hybrid"
C.OUT, C.UP = ROOT / "results/hybrid", ROOT / "results/hybrid/upload"
C.MOST_H = 2
MODEL = "camera_sonar_009500"
CODE = ("subvla_core", "scripts", "config", "ros2_ws", "third_party", "tools", "tests", "docs/retrain")
C.RESERVE_S = 1800
OLD_JOB = C.job


def pack():
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *CODE], capture_output=True, text=True, check=True).stdout.strip():
        raise V.Stop("code has changes that are not committed")
    up = C.UP
    up.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "-o", str(up / "code.tar"), "HEAD", "--", *CODE], check=True)
    with tarfile.open(up / "suites.tar", "w") as t:
        for s in (1, 2, 3, 4251):
            t.add(ROOT / f"results/dev_suites/seed{s}", f"suites/seed{s}")
    with tarfile.open(up / "tokenizer.tar", "w") as t:
        t.add(ROOT / "models/smolvlm2_meta", "smolvlm2_meta")
    (up / f"{MODEL}.tar").unlink(missing_ok=True)
    os.link(ROOT / f"results/training/light/{MODEL}.tar", up / f"{MODEL}.tar")
    files = ["code.tar", "suites.tar", "tokenizer.tar", f"{MODEL}.tar"]
    for f in files:
        with tarfile.open(up / f) as t:
            if bad := [n for n in t.getnames() if "heldout/" in n or "heldout_v2" in n or n.endswith("heldout") or "api_key" in n or "vast_key" in n]:
                raise V.Stop(f"must not be uploaded: {bad[:3]}")
    (up / "MANIFEST.json").write_text(json.dumps({"files": {f: sha(up / f) for f in files}, "models": {MODEL: sha(ROOT / f"models/vla/{MODEL}/pretrained_model/model.safetensors")}}, indent=1))
    print({f: f"{(up / f).stat().st_size / 1e6:.1f} MB" for f in files})


def job(what):
    text, b = OLD_JOB(what), f"python3 tools/vast_compare/box_run.py {what} --until"
    if text.count(b) != 1:
        raise V.Stop("compare.py has changed: look at job()")
    return text.replace(b, "python3 tools/hybrid/box_hybrid.py --until")


C.job = job


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["pack", "offers", "check", "resume", "clean"])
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
                print(f"machine {o['machine_id']}: ${o['dph_total']:.3f}/h + ${t:.2f} traffic, {o['cpu_name']}, {o['cpu_ghz']:.1f} GHz, {o['cpu_cores_effective']:.0f} threads, {o.get('geolocation')}, reliability {o['reliability2']:.3f}")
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
