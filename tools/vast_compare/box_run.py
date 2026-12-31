#!/usr/bin/env python3
"""On the rented box: smoke test, or the comparison (before -> after -> baseline). Same runner, grading and code as on the laptop (scripts/dev_run.py).

The box is itself a container, so Gazebo and the model server are plain processes here instead of two containers; everything else is unchanged.
Every finished case is also printed ("SUBVLA EP ..."): `vastai logs` then holds all scores, even if no direct connection is possible.
  box_run.py smoke | compare        --sim toy --server FILE: offline rehearsal
"""
import argparse
import gzip
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import yaml  # noqa: E402
from subvla_core import exam  # noqa: E402
from subvla_core.gazebo_backend import WALL_LIMIT_S, GazeboFault  # noqa: E402

FLAGS = "vla_steady_still,vla_arm_gate"
PARTS = (("before", "vla", ""), ("after", "vla", FLAGS), ("baseline", "baseline", ""))
SMOKE = (("mission_v1", "both", 0), ("blind_v1", "both", 0), ("mission_v1", "both", "spoken"))       # old cases (seed 1): the fresh ones stay fresh


class BoxBackend:
    """gazebo_backend.GazeboBackend without Docker."""
    name = "gazebo on a rented box"
    worker, more_env = "subvla_core.worker", {}                                 # tools/last_check flies some cases with its own wrapper around the worker

    def __init__(self, raw, heard, sim="gazebo", server=None):
        self.raw, self.heard, self.sim, self.real = Path(raw), heard, sim, sim == "gazebo"
        self.out, self.server, self.command = Path(tempfile.mkdtemp(prefix="subvla_")), None, server

    def run(self, job, case, limit_s):
        given = {"job": job, "case": case, "limit_s": limit_s}
        if case.get("input") == "spoken":
            if case["instruction"] not in self.heard:
                raise GazeboFault("no speech for this case")
            given["heard"] = self.heard[case["instruction"]]                    # understood once on the laptop, the same for all three parts
        if job["controller"] == "vla" and job["suite"] != "danger_v1":
            self.start_server()
        path = self.out / f"{uuid.uuid4().hex}.json"
        env = {**os.environ, "SUBVLA_SIM": self.sim, "SUBVLA_VLA_SOCKET": str(self.out / "vla.sock"), "GZ_IP": "127.0.0.1", "OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1", **self.more_env}
        env.pop("DISPLAY", None)
        source = "source /opt/ros/jazzy/setup.bash && " if self.real else ""
        done = subprocess.run(["timeout", "-k", "5", str(WALL_LIMIT_S), "bash", "-c", f"{source}exec '{'python3' if self.real else sys.executable}' -m {self.worker} '{path}'"],
                              input=json.dumps(given), capture_output=True, text=True, cwd=ROOT, env=env)
        self.raw.mkdir(parents=True, exist_ok=True)
        name = job["key"].replace("/", "_")
        (self.raw / f"{name}.log").write_text((done.stdout + done.stderr)[-20000:])
        if not path.exists():
            raise GazeboFault("NoRecord")
        data = json.loads(path.read_text())
        path.unlink()
        with gzip.open(self.raw / f"{name}.json.gz", "wt") as f:
            json.dump(data, f)
        if "error" in data:
            raise type(data["error"], (GazeboFault,), {})()
        pictures = path.with_name(path.name + ".zip")
        if pictures.exists():
            data["record"]["zip"] = pictures.read_bytes()
            pictures.unlink()
        return data["record"]

    def start_server(self, wait_s=300):
        if self.server and self.server.poll() is None:
            return
        m = yaml.safe_load((ROOT / "config/exam.yaml").read_text())["models"]
        (self.out / "vla.ready").unlink(missing_ok=True)
        cmd = self.command or ["/workspace/vla/bin/python", "scripts/vla_server.py", "--tokenizer", m["tokenizer"], *(x for k, p in m.items() if k != "tokenizer" for x in ("--model", f"{k}={p}"))]
        self.raw.mkdir(parents=True, exist_ok=True)
        with open(self.raw / "model_server.log", "a") as log:
            self.server = subprocess.Popen([*cmd, "--socket", str(self.out / "vla.sock")], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "HF_HUB_OFFLINE": "1"})
        end = time.monotonic() + wait_s
        while not (self.out / "vla.ready").exists():
            if time.monotonic() > end or self.server.poll() is not None:
                raise GazeboFault("the model server did not start")
            time.sleep(0.5)

    def close(self):
        if self.server and self.server.poll() is None:
            self.server.terminate()
            self.server.wait(20)
        for p in self.out.glob("*"):
            p.unlink()
        self.out.rmdir()


def show(path, record, real=exam.append):
    real(path, record)
    print("SUBVLA EP" if path.name == "episodes.jsonl" else "SUBVLA SIM ERROR", path.parent.parent.name, json.dumps(record), flush=True)


def drawn_by():
    """What Gazebo drew with, from its own log."""
    for f in Path.home().glob(".gz/rendering/ogre2.log"):
        for line in f.read_text(errors="replace").splitlines():
            if "GL_RENDERER" in line:
                return line.split("=", 1)[-1].strip()
    return "unknown"


def smoke(a, heard, state):
    cfg = {**yaml.safe_load((ROOT / "config/exam.yaml").read_text()), "runs": 1}
    suites = exam.load_suites(a.data / "seed1")
    os.environ["SUBVLA_FLAGS"] = ",".join(cfg["flags"])
    b, rows, limits = BoxBackend(a.out / "smoke/raw", heard, a.sim, a.server), [], cfg["time_limit_s"]
    scoring = {**cfg["problem_known"], "torque_max_nm": exam.Limits.load().wrist_torque_max_nm}
    boxes = exam.Checker().boxes
    try:
        b.start_server()                                                        # loading the models (about 40 s) is not part of the pace
        for who in ("vla", "baseline"):
            jobs = exam.all_jobs(suites, who, cfg)
            for suite, arm, which in SMOKE[: 3 if who == "vla" else 1]:
                found = [(j, c) for j, c in jobs if j["suite"] == suite and j["arm"] == arm and (which != "spoken" or c.get("input") == "spoken")]
                job, case = found[which if isinstance(which, int) else 0]
                t0 = time.time()
                r = b.run(job, case, limits[suite])
                row = {**job, **exam.grade_world(suite, case, r, scoring, boxes), **{k: r[k] for k in ("latency_p50_ms", "latency_p95_ms", "crashed")}, "wall_s": round(time.time() - t0, 1), "at": exam.now()}
                rows.append(row)
                exam.append(a.out / "smoke/x/episodes.jsonl", row)
                state(phase="smoke", done=len(rows))
    finally:
        b.close()
    v = [r for r in rows if r["controller"] == "vla"]
    pace = lambda q: round(sum(r["wall_s"] for r in q) / max(1e-9, sum(r["sim_s"] for r in q)), 2)
    vla, base = pace(v), pace([r for r in rows if r["controller"] == "baseline"])
    one, two = 4070 * vla / 3600 + 0.05, 2150 * base / 3600                   # simulated seconds of one part, measured on the laptop (seed 4251 before; seed 1 baseline)
    s = {"cases": len(rows), "robot_software_crashed": sum(bool(r["crashed"]) for r in rows), "drawn_by": drawn_by(), "answer_p95_ms": max(r["latency_p95_ms"] for r in v),
         "seconds_per_simulated_second": {"vla": vla, "baseline": base}, "hours_ESTIMATE": {"comparison": round(2 * one + two, 2), "exam_x3_with_baseline": round(3 * (one + two), 2)}}
    (a.out / "smoke_summary.json").write_text(json.dumps(s, indent=1))
    print("SUBVLA SMOKE", json.dumps(s), flush=True)
    return 0 if not s["robot_software_crashed"] else 1


def compare(a, heard, state):
    import dev_run
    complete = True
    os.environ["GPU_LOCK_OWNER_PID"] = str(os.getpid())                         # dev_run asks for the laptop's machine lock; this box runs nothing else
    dev_run.backend = lambda sim, raw: BoxBackend(raw, heard, a.sim, a.server)
    for name, who, flags in PARTS:
        left = (a.until - time.time()) / 3600 if a.until else 1000
        if left <= 0:
            return 3
        state(phase=name)
        sys.argv = ["dev_run.py", who, "--suites", str(a.data / "seed4251"), "--out", str(a.out / name), "--sim", a.sim, "--hours", str(left), *(["--flags", flags] if flags else [])]
        dev_run.main()                                                          # 1 = not good enough for the exam: that is a result, not an error
        s = json.loads((a.out / name / "dev_summary.json").read_text())
        if s.get("stopped") == "time limit reached":                            # the money is nearly used up: stopped cleanly between two cases
            print("SUBVLA stopped cleanly in part", name, flush=True)
            return 3
        if s.get("stopped") or s["episodes"]["k"] < s["episodes"]["n"]:
            print("SUBVLA part", name, "is not complete:", s.get("stopped"), flush=True)
            if s.get("stopped"):
                return 1
            complete = False                                                    # a case without a usable record must not keep the other parts from running
    return 0 if complete else 1


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["smoke", "compare"])
    p.add_argument("--data", type=Path, default=Path("/workspace/up/suites"))
    p.add_argument("--out", type=Path, default=Path("/workspace/out"))
    p.add_argument("--sim", choices=["gazebo", "toy"], default="gazebo")
    p.add_argument("--server", nargs="+")
    p.add_argument("--until", type=float, help="no new case after this moment (seconds since 1970)")
    a = p.parse_args()
    exam.append = show
    known = {}

    def state(**k):
        known.update(k, at=time.strftime("%H:%M:%S", time.gmtime()))
        (a.out / "state.json").write_text(json.dumps(known))
        print("SUBVLA STATE", json.dumps(known), flush=True)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "smoke/x").mkdir(parents=True, exist_ok=True)
    return (smoke if a.what == "smoke" else compare)(a, json.loads((a.data / "heard.json").read_text()), state)


if __name__ == "__main__":
    sys.exit(main())
