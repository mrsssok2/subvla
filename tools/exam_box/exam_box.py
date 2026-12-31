#!/usr/bin/env python3
"""The held-out exam on one rented Vast box, laptop side. 3 runs each: VLA alone, baseline, hybrid. Renting, timer, upload, copying home, deleting: tools/vast_compare/compare.py.

  exam_box.py pack                                  run by the USER after the freeze: the upload, with the committed repository and the private cases. Prints names and sizes only
  exam_box.py offers                                free
  exam_box.py exam --max-usd 2.50 [--machine N]     RENTS, runs the exam, results home every minute, deletes the box
  exam_box.py resume | clean
  exam_box.py collect                               puts results and ledger into the project (results/exam2, docs/exam2/ledger.jsonl)
A box that broke down or ran out of money: `collect`, `pack` and `exam` again. The new box goes on with the finished episodes. Finished episodes are never repeated.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tools/vast_compare")]
import compare as C  # noqa: E402
from subvla_core import exam  # noqa: E402

V, sha = C.V, C.sha
C.APPROVED_USD = None               # the approved exam (2026-12-31, at most $2.00) is done: about $1.09. A new one needs a new yes. None: nothing can be rented
E = exam.places(ROOT)
C.LABEL = V.LABEL = "subvla-exam2"
C.OUT, C.UP = ROOT / "results/exam2_box", ROOT / "results/exam2_box/upload"
C.DISK, C.MOST_H, C.RESERVE_S, C.IDLE_S = 60, 6, 9000, 1800
C.GB_IN = 17.0                      # Gazebo, PyTorch, base model, Whisper (ESTIMATE)
C.DELETE_AFTER = (0, C.OUT_OF_MONEY, 4)               # 4: this machine answers too slowly, the exam was not touched
OLD_JOB = C.job


def pack():
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "subvla_core", "scripts", "config", "ros2_ws", "third_party", "tools", str(E["papers"])], capture_output=True, text=True, check=True).stdout.strip():
        raise V.Stop("something is not committed (code, checksums or freeze.json)")
    if not (E["papers"] / "freeze.json").exists():
        raise V.Stop("not frozen yet")
    up = C.UP
    shutil.rmtree(up, ignore_errors=True)
    up.mkdir(parents=True)
    subprocess.run(["git", "-C", str(ROOT), "bundle", "create", str(up / "repo.bundle"), "HEAD"], check=True, capture_output=True)
    with tarfile.open(up / "cases.tar", "w") as t:              # not in the repository; goes to the rented box only, encrypted on the way, and is deleted with it
        for name in exam.COUNTS:
            t.add(E["cases"] / f"{name}.yaml", f"{E['cases'].name}/{name}.yaml")
    with tarfile.open(up / "suites.tar", "w") as t:
        t.add(ROOT / "results/dev_suites/seed1", "suites/seed1")
    with tarfile.open(up / "tokenizer.tar", "w") as t:
        t.add(ROOT / "models/smolvlm2_meta", "smolvlm2_meta")
    with tarfile.open(up / "before.tar", "w") as t:             # finished episodes of an earlier box
        for name, at in (("exam", E["results"]), ("ledger.jsonl", E["papers"] / "ledger.jsonl")):
            if at.exists():
                t.add(at, name)
    for m in C.MODELS:
        os.link(ROOT / f"results/training/light/{m}.tar", up / f"{m}.tar")
    files = ["repo.bundle", "cases.tar", "suites.tar", "tokenizer.tar", "before.tar", *(f"{m}.tar" for m in C.MODELS)]
    (up / "MANIFEST.json").write_text(json.dumps({"files": {f: sha(up / f) for f in files}, "models": {m: sha(ROOT / f"models/vla/{m}/pretrained_model/model.safetensors") for m in C.MODELS}}, indent=1))
    print({f: f"{(up / f).stat().st_size / 1e6:.1f} MB" for f in files})


def job(what):
    text = OLD_JOB(what)
    for a, b in (("tar -xf up/code.tar -C subvla", "rm -rf subvla && git clone -q up/repo.bundle subvla && tar -xf up/cases.tar -C subvla && ([ -d out/exam ] || tar -xf up/before.tar -C out)"),
                 ("bash subvla/tools/vast_compare/box_setup.sh &&", "bash subvla/tools/vast_compare/box_setup.sh && bash subvla/tools/exam_box/setup_speech.sh &&"),
                 (f"python3 tools/vast_compare/box_run.py {what} --until", "python3 tools/exam_box/box_exam.py --until")):
        if text.count(a) != 1:
            raise V.Stop("compare.py has changed: look at job()")
        text = text.replace(a, b)
    return text


C.job = job


def collect():
    """Newest box's results into the project. Refuses to lose finished episodes."""
    box = json.loads((C.OUT / "now.json").read_text())["box"]
    src, dst = C.home(box) / "exam", E["results"]
    lines = lambda p: p.read_text().splitlines() if p.exists() else []
    for who in ("vla", "baseline", "hybrid"):
        old, new = (lines(d / who / "episodes.jsonl") for d in (dst, src))
        if old != new[: len(old)]:
            raise V.Stop(f"{who}: the results here are not the beginning of those from the box. Nothing copied")
    shutil.copytree(src, dst, dirs_exist_ok=True)
    if (C.home(box) / "ledger.jsonl").exists():
        shutil.copy(C.home(box) / "ledger.jsonl", E["papers"] / "ledger.jsonl")
    print({who: len(lines(dst / who / "episodes.jsonl")) for who in ("vla", "baseline", "hybrid")}, "episodes; now commit the ledger in docs/exam2")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["pack", "offers", "exam", "resume", "clean", "collect"])
    p.add_argument("--max-usd", type=float, default=0)
    p.add_argument("--machine", type=int, nargs="+")
    p.add_argument("--key", type=Path, default=ROOT / "results/tools/vast_key.pub")
    p.add_argument("--poll", type=float, default=10)
    p.add_argument("--every", type=float, default=60)
    a = p.parse_args()
    os.environ["PATH"] += f":{ROOT / 'results/tools/vast/bin'}"
    C.OUT.mkdir(parents=True, exist_ok=True)
    try:
        if a.what in ("pack", "collect"):
            return pack() if a.what == "pack" else collect()
        if a.what == "offers":
            print("credit: $%.2f" % float(V.vast("show", "user").get("credit") or 0), "| high ports reachable:", V.network_ok())
            for o in sorted(V.vast("search", "offers", C.QUERY.replace("cpu_ghz>=3.0", "cpu_ghz>=5.0"), "--storage", C.DISK, "-o", "dph"), key=lambda o: o["dph_total"])[:8]:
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
