#!/usr/bin/env python3
"""The held-out exam. Prints ids, scores and rule names only.

  exam.py check                                   is everything ready and unchanged since the freeze?
  exam.py freeze --user-ok "the user's words"     fix code, settings, models and cases (only after the user's OK)
  exam.py run [--controller vla|hybrid|baseline] [--hours 8]      start or continue the exam (use scripts/run_exam.sh)
  exam.py run --dev FOLDER [--fake]               the same with development cases; --fake needs no simulator
  exam.py report                                  VLA alone, hybrid and baseline side by side
"""
import argparse
import importlib
import json
import os
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core import exam  # noqa: E402


def preflight(cfg, real):
    if not real:
        return
    free = shutil.disk_usage(ROOT).free / 1e9
    ram = next(int(x.split()[1]) for x in open("/proc/meminfo") if x.startswith("MemAvailable")) / 1e6
    if free < cfg["min_free_disk_gb"] or ram < cfg["min_free_ram_gb"]:
        raise exam.ExamStop(f"not enough room: {free:.1f} GB disk, {ram:.1f} GB memory free")
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        raise exam.ExamStop("the machine lock is not held: use scripts/run_exam.sh")


def make_backend(fake):
    if fake:
        from subvla_core.fake_backend import FakeBackend
        return FakeBackend()
    try:
        return importlib.import_module("subvla_core.gazebo_backend").GazeboBackend()
    except ModuleNotFoundError:
        raise exam.ExamStop("the Gazebo part is not built yet (block A5)") from None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["check", "freeze", "run", "report"])
    p.add_argument("--user-ok")
    p.add_argument("--controller", choices=list(exam.CONTROLLERS), default="vla")
    p.add_argument("--hours", type=float)
    p.add_argument("--dev", type=Path)
    p.add_argument("--fake", action="store_true")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    cfg = yaml.safe_load((ROOT / "config/exam.yaml").read_text())
    place = exam.places(ROOT)
    if a.action == "freeze":
        print("frozen as", exam.freeze(ROOT, a.user_ok)["id"], "- now commit", (place["papers"] / "freeze.json").relative_to(ROOT))
        return 0
    if a.action == "check":
        print("ready, unchanged since freeze", exam.check_freeze(ROOT)["id"])
        return 0
    if a.action == "report":
        two = []
        for c in ("vla", "baseline", "hybrid"):
            f = place["results"] / c / "summary.json"
            if not f.exists():
                raise exam.ExamStop(f"no {c} report yet")
            two.append(json.loads(f.read_text()))
        print(exam.compare(*two))
        return 0
    if a.dev:
        if exam.is_exam_folder(ROOT, a.dev):
            raise exam.ExamStop("--dev must not point to exam cases")
        suites = exam.load_suites(a.dev)
        identity = {"kind": "dev", "real": not a.fake, 
                    "id": exam.sha((exam.loose_hash(ROOT) + json.dumps(suites, sort_keys=True)).encode())[:16]}
        out = a.out or ROOT / f"results/exam_dev/{'fake' if a.fake else 'gazebo'}_{a.controller}_{identity['id'][:8]}"
        first = lambda: None
    else:
        if a.fake:
            raise exam.ExamStop("the pretend simulator is not allowed on the held-out exam")
        if a.out:
            raise exam.ExamStop("the exam's results folder is fixed")
        if os.environ.get("SUBVLA_SCRIPT_FROM_M"):
            raise exam.ExamStop("SUBVLA_SCRIPT_FROM_M is set: the exam uses the frozen distance")
        frozen = exam.check_freeze(ROOT)
        exam.check_ledger(ROOT, frozen)
        first = lambda: exam.enter_ledger(ROOT, frozen, a.controller)
        suites = exam.load_suites(place["cases"], exam.read_pins(ROOT))
        identity = {"kind": "heldout", "real": True, "id": frozen["id"], "exam": place["number"]}
        out = place["results"] / a.controller
    preflight(cfg, not a.fake)
    backend = make_backend(a.fake)
    os.environ["SUBVLA_FLAGS"] = ",".join(exam.flags_for(a.controller, cfg))
    try:
        s = exam.run_exam(out, suites, a.controller, backend, cfg, identity, a.hours, before_first=first)
    finally:
        backend.close()
    print(s["result"], "-", out / "SUMMARY.md")
    return {"PASS": 0, "FAIL": 1}.get(s["result"], 3)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except exam.ExamStop as e:
        print("STOP:", e)
        sys.exit(2)
