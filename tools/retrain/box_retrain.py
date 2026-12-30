#!/usr/bin/env python3
"""On the rented box: the whole retraining, in this order. Same command again = goes on where it stopped.

1 record corrections  2 their pictures  3 convert and merge with the old examples  4 train camera + sonar  5 first check (docs/retrain/first_check.md)
6 only if passed: train camera only. Everything worth keeping lands in --out, which the laptop copies home every minute.
Exit codes: 0 finished (passed or not: see verdict.json), 3 stopped cleanly because the money is nearly used up, 1 something is broken.
"""
import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tools/vast_compare")]
import yaml  # noqa: E402
from box_run import BoxBackend, show  # noqa: E402
from subvla_core import exam, takeover  # noqa: E402
from subvla_core.recorder import why_not  # noqa: E402
from subvla_core.vla_pilot import load_config  # noqa: E402

PY = "/workspace/vla/bin/python"
BAR, CASES = 8, 20                              # docs/retrain/first_check.md. Fixed before any training
EARLY, USABLE = 12, 0.4                         # after this many tries at least this share must be usable: the new teacher has never flown in Gazebo before
MORE = 1.6                                      # at most this many tries per wanted example
CHECK_S = 1500                                  # time the first check needs (ESTIMATE: 40 cases)


class OutOfMoney(Exception):
    pass


class Broken(Exception):
    pass


class TakeOverBackend(BoxBackend):
    """Its own model server for each worker, with the camera + sonar model only: a server talks to one robot at a time."""
    def run(self, job, case, limit_s):
        if job.get("lead") == "vla":
            self.start_server()
        return super().run(job, case, limit_s)


class Retrain:
    def __init__(self, a):
        self.a, self.out, self.work, self.cfg = a, a.out, a.work, load_config()
        self.plan, self.lock, self.known = self.cfg["retrain"], threading.Lock(), {}
        if a.few:                               # rehearsal
            self.plan = {**self.plan, "examples": [[w, k, a.few] for w, k, _ in self.plan["examples"]]}
        self.demos = self.work / "corrections"
        for d in (self.out / "light", self.demos / "demos"):
            d.mkdir(parents=True, exist_ok=True)

    def say(self, **k):
        self.known |= k | {"at": time.strftime("%H:%M:%S", time.gmtime())}
        (self.out / "state.json").write_text(json.dumps(self.known))
        print("SUBVLA STATE", json.dumps(self.known), flush=True)

    def left(self):
        return self.a.until - time.time() if self.a.until else 1e9

    def need(self, seconds, what):
        if self.left() < seconds:
            raise OutOfMoney(f"{what} needs {seconds / 60:.0f} min, the money pays for {self.left() / 60:.0f}")

    def server(self, folder):
        m = self.cfg["models"]["tokenizer"]
        return self.a.server or [PY, "scripts/vla_server.py", "--tokenizer", m, "--model", f"camera_sonar={folder}"]

    # ---- 1 and 2
    def tries(self):
        f = self.out / "tries.jsonl"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def one(self, backend, lead, skill, seed):
        name, t0, why, frames = f"{lead}_{skill}_{seed:04d}", time.monotonic(), None, 0
        case = takeover.case(skill, seed, lead, self.cfg["record"]["wrong_map"])
        job = {"key": name, "controller": "takeover", "suite": "mission_v1", "arm": "both", "seed": takeover.FIRST + seed, "record": self.cfg["record"], "lead": lead}
        try:
            rec = backend.run(job, case, None)
            demo = rec.pop("demo")
            frames = len(demo["frames"])
            why = why_not(demo, exam.grade_world("mission_v1", case, rec, self.scoring, self.boxes))
            if why is None:
                d = self.demos / "demos" / name
                d.mkdir(parents=True, exist_ok=True)
                (d / "demo.tmp").write_bytes(gzip.compress(json.dumps(demo).encode(), 6))
                (d / "demo.tmp").rename(d / "demo.json.gz")
        except Exception as e:                  # one bad flight must not end the recording
            why = type(e).__name__
        with self.lock, open(self.out / "tries.jsonl", "a") as f:
            f.write(json.dumps({"name": name, "lead": lead, "skill": skill, "ok": why is None, "why": why, "frames": frames, "wall_s": round(time.monotonic() - t0, 1)}) + "\n")
        return why is None

    def record(self):
        cfg = yaml.safe_load((ROOT / "config/exam.yaml").read_text())
        self.scoring, self.boxes = {**cfg["problem_known"], "torque_max_nm": exam.Limits.load().wrist_torque_max_nm}, exam.Checker().boxes
        os.environ["SUBVLA_FLAGS"] = "vla"      # no danger checker: the teacher's commands must be flown as they are
        for lead, skill, want in self.plan["examples"]:
            mine = [r for r in self.tries() if (r["lead"], r["skill"]) == (lead, skill)]
            good, done, seeds = sum(r["ok"] for r in mine), {r["name"] for r in mine}, iter(range(int(MORE * want) + 1))
            workers = self.a.vla_workers if lead == "vla" else self.a.workers
            backends = [TakeOverBackend(self.work / f"raw_{i}", {}, self.a.sim, self.server("models/vla/camera_sonar_009500/pretrained_model")) for i in range(workers)]
            count, tried = [good], [len(mine)]

            def go(b):
                while count[0] < want:
                    self.need(self.train_s() + CHECK_S, "training after recording")
                    with self.lock:
                        s = next((x for x in seeds if f"{lead}_{skill}_{x:04d}" not in done), None)
                    if s is None:
                        return
                    ok = self.one(b, lead, skill, s)
                    with self.lock:
                        count[0] += ok
                        tried[0] += 1
                    if tried[0] >= EARLY and count[0] < USABLE * tried[0]:
                        raise Broken(f"only {count[0]} of the first {tried[0]} examples are usable ({lead}, {skill})")
                    if ok and count[0] % 10 == 0:
                        self.say(phase="recording", who=lead, skill=skill, usable=count[0], wanted=want)
            try:
                with ThreadPoolExecutor(workers) as pool:
                    list(pool.map(go, backends))
            finally:
                for b in backends:
                    b.close()
            if count[0] < 0.75 * want:
                raise Broken(f"only {count[0]} of {want} usable examples ({lead}, {skill}): {dict(Counter(r['why'] for r in self.tries() if r['lead'] == lead and not r['ok']))}")

    def pictures(self):
        jobs = [d for d in sorted((self.demos / "demos").iterdir()) if (d / "demo.json.gz").exists() and not (d / "pictures.zip").exists()]
        backends = [BoxBackend(self.work / f"rawp_{i}", {}, self.a.sim) for i in range(self.a.vla_workers)]
        free = list(backends)

        def go(d):
            self.need(self.train_s() + CHECK_S, "training after the pictures")
            with self.lock:
                b = free.pop()
            try:
                demo = json.loads(gzip.decompress((d / "demo.json.gz").read_bytes()))
                got = b.run({"key": d.name, "controller": "replay", "suite": "mission_v1", "arm": "both", "seed": demo["seed"]}, demo, None)["zip"]
                (d / "pictures.tmp").write_bytes(got)
                (d / "pictures.tmp").rename(d / "pictures.zip")
            except OutOfMoney:
                raise
            except Exception as e:
                print("SUBVLA no pictures for", d.name, type(e).__name__, flush=True)
            finally:
                with self.lock:
                    free.append(b)
        try:
            with ThreadPoolExecutor(len(backends)) as pool:
                for i, _ in enumerate(pool.map(go, jobs), 1):
                    if i % 25 == 0:
                        self.say(phase="pictures", done=i, of=len(jobs))
        finally:
            for b in backends:
                b.close()
        names = sorted(d.name for d in (self.demos / "demos").iterdir() if (d / "pictures.zip").exists())
        if len(names) < 0.9 * len(list((self.demos / "demos").iterdir())):
            raise Broken("too many corrections without pictures")
        (self.demos / "list.txt").write_text("".join(f"{n}\n" for n in names))

    # ---- 3
    def must(self, cmd, log):
        with open(self.out / log, "a") as f:
            if subprocess.run([str(c) for c in cmd], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT).returncode:
                raise Broken(f"see {log}")

    def dataset(self):
        both = self.work / "both"
        if (self.work / "both.DONE").exists():
            return both
        self.say(phase="converting")
        for d in (self.work / "new", both):
            shutil.rmtree(d, ignore_errors=True)
        self.must([PY, "scripts/vla_to_lerobot.py", "--demos", self.demos / "demos", "--list", self.demos / "list.txt", "--out", self.work / "new"], "convert.log")
        self.must([PY, "tools/retrain/merge.py", self.a.old, self.work / "new", both], "merge.log")
        shutil.copytree(self.work / "new", self.out / "new_dataset", dirs_exist_ok=True)      # small (videos): it goes home
        (self.work / "both.DONE").touch()
        return both

    # ---- 4 and 6
    def train_s(self):
        return self.plan["steps"] * self.a.step_s * 1.1

    def train(self, model, data):
        from scripts.vla_box import sha, speed
        steps, runs = self.plan["steps"], self.work / "runs"
        tar, last = self.out / f"light/{model}_r{steps:06d}.tar", runs / model / "checkpoints/last"
        whole = ROOT / f"models/vla/{model}_r{steps:06d}"
        if tar.exists() and whole.exists():
            return whole / "pretrained_model"
        after = CHECK_S if model == "camera_sonar" else 300
        self.need(self.train_s() + after, f"training {model}")
        self.say(phase="training", model=model, steps=steps)
        runs.mkdir(exist_ok=True)
        shutil.rmtree(runs / model, ignore_errors=True)
        args = {"policy.path": ROOT / f"models/vla/{model}_009500/pretrained_model", "policy.push_to_hub": "false", "policy.device": "cuda", "policy.scheduler_decay_steps": steps,
                "dataset.repo_id": "subvla/demos", "dataset.root": data, "dataset.video_backend": "pyav", "batch_size": self.plan["batch"], "num_workers": 8, "steps": steps,
                "wandb.enable": "false", "output_dir": runs / model, "job_name": model, "log_freq": 50, "save_freq": steps}
        cmd = [PY, "scripts/vla_train.py", *(f"--{k}={v}" for k, v in args.items()), f"--subvla.still_random={self.plan['still_random']}", *(["--subvla.camera_only"] if model == "camera_only" else [])]
        log, t0, told = self.out / f"train_{model}.log", time.time(), 0
        with open(log, "w") as f:
            p = subprocess.Popen([str(c) for c in cmd], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
            try:
                while p.poll() is None:
                    time.sleep(5)
                    text = log.read_text(errors="replace")
                    seen = re.findall(r"step:(\d+(?:\.\d+)?K?) .*?loss:([\d.]+|nan)", text)
                    if time.time() - told > 60 and seen:
                        told = time.time()
                        self.say(step=seen[-1][0], loss=float(seen[-1][1]), minutes=round((told - t0) / 60, 1))
                    if len(re.findall(r"updt_s:", text)) == 6:                  # after about 300 steps the pace is known
                        rest = speed(text) * (steps - 300) * 1.05
                        if rest + after > self.left():
                            raise OutOfMoney(f"training {model} would take {rest / 60:.0f} more minutes")
                    if self.left() < after:
                        raise OutOfMoney(f"training {model}")
            finally:
                if p.poll() is None:
                    p.terminate()
                    p.wait(60)
        if p.returncode or not last.exists() or int(last.resolve().name) != steps:
            raise Broken(f"training {model} ended with code {p.returncode}")
        self.must([PY, "tools/retrain/pack_model.py", last.resolve(), self.a.base or "-", tar, whole], f"pack_{model}.log")
        self.say(phase="trained", model=model, sha256=sha(tar)[:16])
        shutil.rmtree(runs / model)
        return whole / "pretrained_model"

    # ---- 5
    def check(self, folder):
        cfg = {**yaml.safe_load((ROOT / "config/exam.yaml").read_text()), "runs": 1}
        want = json.loads((ROOT / "docs/retrain/first_check_cases.json").read_text())
        scoring, boxes = {**cfg["problem_known"], "torque_max_nm": exam.Limits.load().wrist_torque_max_nm}, exam.Checker().boxes
        jobs = []
        for seed in dict.fromkeys(w["seed"] for w in want):
            cases = {c["id"]: c for c in yaml.safe_load((self.a.suites / f"seed{seed}/blind_v1.yaml").read_text())["cases"]}
            for w in (w for w in want if w["seed"] == seed):
                if exam.sha(json.dumps(cases[w["id"]], sort_keys=True).encode())[:16] != w["case_sha256"]:
                    raise Broken("a case of the first check is not the one that was fixed")
            leaks = [c["id"] for c in cases.values() if c["expect"] == "done" and c["steps"][0]["skill"] == "find_leak"]
            jobs += [(kind, seed, cases[i]) for kind, ids in (("valve", [w["id"] for w in want if w["seed"] == seed]), ("leak", leaks)) for i in ids]
        jobs.sort(key=lambda j: j[0] != "valve")                                # the valves decide, so they come first
        os.environ["SUBVLA_FLAGS"] = ",".join(cfg["flags"])                     # as in the exam: the two flags of the first exception are not in there
        log = self.out / "check/x/episodes.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        done = exam.read_log(log)
        b = BoxBackend(self.out / "check/raw", {}, self.a.sim, self.server(folder))
        try:
            for kind, seed, case in jobs:
                key = f"check/{kind}/seed{seed}/{case['id']}/both"
                if key in done:
                    continue
                self.need(240, "the next case")
                job = {"key": key, "controller": "vla", "run": 1, "suite": "blind_v1", "arm": "both", "id": case["id"], "seed": int(exam.sha(f"1/blind_v1/{case['id']}".encode())[:8], 16)}
                for attempt in range(1, cfg["tries_per_episode"] + 1):
                    try:
                        r = b.run(job, case, cfg["time_limit_s"]["blind_v1"])
                        g = exam.grade_world("blind_v1", case, r, scoring, boxes)
                        exam.append(log, {**job, "kind": kind, **g, "latency_p95_ms": r["latency_p95_ms"], "crashed": r["crashed"], "attempt": attempt, "at": exam.now()})
                        break
                    except Exception as e:
                        print("SUBVLA no grade", key, attempt, type(e).__name__, flush=True)
        finally:
            b.close()
        rows = list(exam.read_log(log).values())
        v = verdict(rows)
        (self.out / "verdict.json").write_text(json.dumps(v, indent=1))
        self.say(phase="checked", **v)
        return v["passed"]

    def answer_time(self, folder):
        """Where the time of an answer goes. Only information: it must never stop the run."""
        if self.a.server is None and not (self.out / "answer_time.json").exists():
            subprocess.run([PY, "tools/retrain/answer_time.py", str(folder), self.cfg["models"]["tokenizer"], str(self.out / "answer_time.json")], cwd=ROOT, timeout=600)

    def go(self):
        try:
            if not (self.demos / "list.txt").exists():
                self.say(phase="recording")
                self.record()
                self.pictures()
            data = self.dataset()
            new = self.train("camera_sonar", data)
            passed = self.check(new)
            self.answer_time(new)
            if passed:
                self.train("camera_only", data)
            self.say(phase="done")
            return 0
        except OutOfMoney as e:
            self.say(phase="stopped", why=f"money: {e}")
            return 3
        except Broken as e:
            self.say(phase="stopped", why=str(e))
            return 1


def verdict(rows):
    """The written bar. A case without a grade is not in `rows` and so counts as not turned."""
    valves = [r for r in rows if r["kind"] == "valve"]
    turned, rules = sum(r["ok"] for r in valves), sum(len(r["rules"]) for r in rows)
    return {"valves_turned": turned, "valves": CASES, "valves_graded": len(valves), "bar": BAR, "broken_rules": rules,
            "leaks_found": sum(r["ok"] for r in rows if r["kind"] == "leak"), "leaks_graded": sum(r["kind"] == "leak" for r in rows), "passed": turned >= BAR and rules == 0}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("/workspace/out"))
    p.add_argument("--work", type=Path, default=Path("/workspace/work"))
    p.add_argument("--old", type=Path, default=Path("/workspace/up/full"), help="the old examples as a LeRobot dataset")
    p.add_argument("--suites", type=Path, default=Path("/workspace/up/suites"))
    p.add_argument("--base", help="weights file of the public base model (default: from Hugging Face)")
    p.add_argument("--until", type=float)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--vla-workers", type=int, default=3)
    p.add_argument("--step-s", type=float, default=0.95, help="seconds per training step (measured 2026-12-24: 0.893 and 0.986)")
    p.add_argument("--sim", choices=["gazebo", "toy"], default="gazebo")
    p.add_argument("--server", nargs="+")
    p.add_argument("--few", type=int, help="rehearsal: this many examples of each kind")
    a = p.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    a.out.mkdir(parents=True, exist_ok=True)
    exam.append = show
    return Retrain(a).go()


if __name__ == "__main__":
    sys.exit(main())
