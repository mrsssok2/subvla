#!/usr/bin/env python3
"""On the rented box: the held-out exam, 3 runs each: VLA alone, scripted baseline, hybrid. Prints ids, scores and rule names only.

It is scripts/exam.py, unchanged, with its freeze check and ledger. Only the simulator's connection is another one (no Docker inside a rented box), and speech runs as a plain program.
Before the first exam case: (1) unchanged since the freeze? (2) answers fast enough on this machine? (3) one spoken DEVELOPMENT case works. If not: stop, the exam stays unused.
Same command again = goes on. Exit codes: 0 finished (passed or not), 3 stopped cleanly (money), 4 the machine is not suitable, 1 broken.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tools/vast_compare")]
import yaml  # noqa: E402
from box_run import BoxBackend  # noqa: E402
from subvla_core import exam, speech  # noqa: E402

PY, EARS = "/workspace/vla/bin/python", "/workspace/speech/bin/python"
FAST_MS = 170                                   # 95 % of the answers in the test before the exam; the limit in flight is 200 ms (config/vla.yaml), which does not move


class ExamBackend(BoxBackend):
    """Hears spoken orders itself, like gazebo_backend.GazeboBackend. The text is never written down or printed."""
    def __init__(self, raw, sim="gazebo", server=None, listener=None):
        super().__init__(raw, {}, sim, server)
        self.speech = speech.Speech(start=listener or self._listen)

    def _listen(self):
        speech.check_files(self.speech.cfg)
        return subprocess.Popen([EARS, str(ROOT / "scripts/speech_worker.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                env={**os.environ, "OMP_NUM_THREADS": str(self.speech.cfg["threads"])})

    def run(self, job, case, limit_s):
        if case.get("input") == "spoken":
            self.heard = {case["instruction"]: self.speech.hear(case["instruction"])}
        return super().run(job, case, limit_s)

    def close(self):
        self.speech.close()
        super().close()


def quiet(path, record, real=exam.append):
    """Into the box's log: only key, scores and rule names."""
    real(path, record)
    if path.name == "episodes.jsonl":
        print("SUBVLA EP exam", json.dumps({k: record.get(k) for k in ("key", "ok", "rules", "fails")}), flush=True)


def place(out):
    """Results and ledger go where the laptop copies them from."""
    (out / "exam").mkdir(parents=True, exist_ok=True)
    (ROOT / "results").mkdir(exist_ok=True)
    e = exam.places(ROOT)
    for link, to in ((e["results"], out / "exam"), (e["papers"] / "ledger.jsonl", out / "ledger.jsonl")):
        if not link.is_symlink():
            if link.exists():
                raise SystemExit(f"{link.name} is already there")
            link.symlink_to(to)


def suitable(out):
    f = out / "answer_time.json"
    if not f.exists():
        m = yaml.safe_load((ROOT / "config/exam.yaml").read_text())["models"]
        subprocess.run([PY, "tools/retrain/answer_time.py", m["camera_sonar"], m["tokenizer"], str(f)], cwd=ROOT, check=True, timeout=600)
    p95 = json.loads(f.read_text())["4_plans"]["p95_ms"]
    print(f"SUBVLA answers on this machine: {p95} ms (95 %), wanted at most {FAST_MS}", flush=True)
    return p95 <= FAST_MS


def rehearse(a, backend):
    """One spoken development case (seed 1). Proves speech, Gazebo and model on this box before the exam is touched."""
    if (a.out / "rehearsal.ok").exists():
        return
    case = next(c for c in yaml.safe_load((a.suites / "seed1/mission_v1.yaml").read_text())["cases"] if c.get("input") == "spoken")
    r = backend.run({"key": "rehearsal/dev", "controller": "vla", "run": 1, "suite": "mission_v1", "arm": "both", "id": case["id"], "seed": 1}, case, 60)
    if r["crashed"] or len(r["samples"]) < 20:
        raise SystemExit("the rehearsal with a development case failed")
    (a.out / "rehearsal.ok").write_text("ok")
    print("SUBVLA rehearsal with one spoken development case: works", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("/workspace/out"))
    p.add_argument("--suites", type=Path, default=Path("/workspace/up/suites"))
    p.add_argument("--until", type=float)
    a = p.parse_args()
    import exam as program                      # scripts/exam.py
    place(a.out)
    exam.append = quiet
    os.environ["GPU_LOCK_OWNER_PID"] = str(os.getpid())                         # the laptop's machine lock; this box runs nothing else
    print("SUBVLA", "unchanged since freeze", exam.check_freeze(ROOT)["id"], flush=True)
    if not suitable(a.out):
        return 4
    os.environ["SUBVLA_FLAGS"] = ",".join(yaml.safe_load((ROOT / "config/exam.yaml").read_text())["flags"])
    b = ExamBackend(a.out / "rehearsal_raw")
    try:
        rehearse(a, b)
    finally:
        b.close()
    return take(a, program)


def take(a, program):
    for who in ("vla", "baseline", "hybrid"):
        left = (a.until - time.time()) / 3600 if a.until else 100
        if left <= 0:
            return 3
        program.make_backend = lambda fake, who=who: ExamBackend(a.out / "exam_raw" / who)
        sys.argv = ["exam.py", "run", "--controller", who, "--hours", str(left)]
        code = program.main()
        s = json.loads((a.out / f"exam/{who}/summary.json").read_text())
        print("SUBVLA", who, s["result"], "episodes", s["episodes"]["k"], "of", s["episodes"]["n"], flush=True)
        if s["stopped"] == "time limit reached":
            return 3
        if s["missing"] or code not in (0, 1):
            return 1
    sys.argv = ["exam.py", "report"]
    program.main()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except exam.ExamStop as e:
        print("SUBVLA STOP:", e, flush=True)
        sys.exit(1)
