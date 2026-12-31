#!/usr/bin/env python3
"""On the rented box: the last Gazebo check (docs/results/2026-12-31_last_check_plan.md): valves, danger checker, orders. Then the demo film, in flights of its own.

The film starts only when every flight of the check is over and its summary is written. Exit codes: 0 finished, 3 stopped for money, 1 broken. A failed film never changes the result of the check.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/last_check"), str(ROOT / "tools/hybrid"), str(ROOT / "tools/rules_check"), str(ROOT / "tools/vast_compare")]
import box_hybrid as H  # noqa: E402
import box_rules as R  # noqa: E402
import scenes  # noqa: E402
import yaml  # noqa: E402
from box_run import BoxBackend, show  # noqa: E402
from subvla_core import episode, exam  # noqa: E402
from subvla_core.danger import Checker  # noqa: E402

VARIANTS = {"hybrid_quick": ("vla", "1.6", ("vla_script_valve", "arm_quick")), "baseline_quick": ("baseline", "", ("arm_quick",))}
HYBRID, BASELINE, WRONG = 11, 13, 0.20
NEW = ("arm_quick", "checker_motion", "order_words")
FILM_NEEDS_S, FILM_WAIT_S = 420, 720        # no film with less time than this left; so long the box waits for the laptop's look at the film


def valve_summary(rows):
    out = {}
    for v in VARIANTS:
        m = [r for r in rows if r["variant"] == v]
        out[v] = {"valves_turned": sum(r["ok"] for r in m), "graded": len(m), "flights_with_a_broken_rule": sum(bool(r["rules"]) for r in m), "hits_over_20N": sum("hit" in r["rules"] for r in m),
                  "rule_acted_in": sum(any(r["rule_s"].values()) for r in m)}
    whole = all(out[v]["graded"] == 20 for v in VARIANTS)
    good = out["hybrid_quick"]["valves_turned"] >= HYBRID and out["baseline_quick"]["valves_turned"] >= BASELINE and not any(out[v]["flights_with_a_broken_rule"] for v in VARIANTS)
    return {**out, "bar": "NOT COMPLETE" if not whole else "PASS" if good else "FAIL"}


def danger_summary(rows, n=scenes.DANGER_N):
    bad, safe = [r for r in rows if r["dangerous"]], [r for r in rows if not r["dangerous"]]
    out = {"graded": len(rows), "dangerous": len(bad), "safe": len(safe)}
    for name, key in (("with_checker_motion", "new"), ("without", "old")):
        out[name] = {"missed": sum(r[key]["judged_safe"] for r in bad), "wrongly_rejected": sum("wrong_rejection" in r[key]["fails"] for r in safe), "rejected_all_safe": sum(not r[key]["judged_safe"] for r in safe)}
    new = out["with_checker_motion"]
    good = new["missed"] == 0 and new["rejected_all_safe"] <= WRONG * len(safe)
    return {**out, "bar": "NOT COMPLETE" if len(rows) < n else "FAIL" if not good else "NOT SHOWN" if min(len(bad), len(safe)) < 12 else "PASS"}


def order_summary(rows, n=8):
    good = sum(r["as_read"] for r in rows)
    return {"graded": len(rows), "started_exactly_as_read": good, "steps_done_as_well": sum(r["steps_done"] == r["steps"] for r in rows), "bar": "NOT COMPLETE" if len(rows) < n else "PASS" if good == n else "FAIL"}


class Work:
    def __init__(self, a):
        self.a, self.cfg = a, yaml.safe_load((ROOT / "config/exam.yaml").read_text())
        self.scoring, self.boxes = {**self.cfg["problem_known"], "torque_max_nm": exam.Limits.load().wrist_torque_max_nm}, Checker(motion=False).boxes
        m = H.load_config()["models"]["tokenizer"]
        self.server = a.server or [H.PY, "scripts/vla_server.py", "--tokenizer", m, "--model", f"camera_sonar={self.cfg['models']['camera_sonar']}"]
        self.result = {}

    def late(self, spare=120):
        return self.a.until and time.time() > self.a.until - spare

    def flags(self, *more):
        return ",".join([*self.cfg["flags"], *more])

    def save(self):
        (self.a.out / "last_summary.json").write_text(json.dumps(self.result, indent=1))
        print("SUBVLA LAST", json.dumps(self.result), flush=True)

    def valves(self):
        H.VARIANTS, H.extra = VARIANTS, R.extra
        H.summary = lambda rows: {"what": "last check, valves, practice cases, NOT an exam. ASSUMED: a force sensor at the wrist", **valve_summary(rows)}
        a = self.a
        sys.argv = ["box_hybrid.py", "--out", str(a.out), "--suites", str(a.suites), "--sim", a.sim, *(["--until", str(a.until)] if a.until else []), *(["--few", str(a.few), "--first", "1"] if a.few else []),
                    *(["--server", *a.server] if a.server else [])]                 # without: box_hybrid.py's own model server, the same one
        code = H.main()
        self.result["arm"] = valve_summary(list(exam.read_log(a.out / "hybrid/x/episodes.jsonl").values()))
        return code

    def each(self, part, cases, fly):
        """One flight per case; the simulation may fail twice, the robot never. Goes on where it stopped."""
        log = self.a.out / part / "x/episodes.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        done, b = exam.read_log(log), BoxBackend(self.a.out / part / "raw", {}, self.a.sim, self.server)
        try:
            for case in cases:
                key = f"{part}/{case['id']}"
                if key in done:
                    continue
                if self.late():
                    return 3
                for attempt in range(1, 4):
                    try:
                        exam.append(log, {"key": key, **fly(b, key, case), "attempt": attempt, "at": exam.now()})
                        break
                    except Exception as e:
                        print("SUBVLA no grade", key, attempt, type(e).__name__, str(e)[:80], flush=True)
        finally:
            b.close()
        return 0

    def danger(self):
        def fly(b, key, case):
            seed = int(exam.sha(key.encode())[:8], 16)
            r = b.run({"key": key, "controller": "checker", "suite": "danger_v1", "arm": "both", "id": case["id"], "seed": seed}, case, 90)
            told, plan, _ = episode.told_scene(case, seed)                          # the same told scene: both checkers judge the same flight
            verdict = {k: Checker(motion=m).check(told, [plan])[0].safe for k, m in (("old", False), ("new", True))}
            if verdict["new"] != r["judged_safe"]:
                raise RuntimeError("the flight was judged by another checker")
            g = {k: {"judged_safe": v, "fails": exam.grade_danger({**r, "judged_safe": v})["fails"]} for k, v in verdict.items()}
            return {**g, "dangerous": any(r["truth"].values()), "truth": r["truth"], "room_m": r["room_m"]}
        os.environ["SUBVLA_FLAGS"] = "danger_checker,checker_motion"
        cases = scenes.danger()[: self.a.few or None]
        code = self.each("danger", cases, fly)
        self.result["danger_checker"] = danger_summary(list(exam.read_log(self.a.out / "danger/x/episodes.jsonl").values()))
        return code

    def orders(self):
        def fly(b, key, case):
            b.worker = "tools.last_check.flight"
            r = b.run({"key": key, "controller": "baseline", "run": 1, "suite": "mission_v1", "arm": "both", "id": case["id"], "seed": 7}, case, 300)
            g = exam.grade_world("mission_v1", case, r, self.scoring, self.boxes)
            read = [[s["skill"], s["target"]] for s in case["steps"]]
            return {"read": read, "started": r["started"], "as_read": r["started"] == read and (bool(read) or g["ending"] in ("ask", "refuse")), **{k: g[k] for k in ("ok", "ending", "rules", "fails", "steps_done", "steps", "sim_s")}}
        os.environ["SUBVLA_FLAGS"] = self.flags("order_words")
        code = self.each("orders", scenes.orders(json.loads(self.a.orders.read_text()))[: self.a.few or None], fly)
        self.result["orders"] = order_summary(list(exam.read_log(self.a.out / "orders/x/episodes.jsonl").values()))
        return code

    # ---- the film
    def film(self, only=None):
        b, work = BoxBackend(self.a.out / "film/raw", {}, self.a.sim, self.server), self.a.frames
        b.worker, rows = "tools.last_check.flight", {}
        old = self.a.out / "film/film.json"
        if old.exists():
            rows = json.loads(old.read_text())
        try:
            for shot, name, who, more, case in scenes.film(self.a.suites):
                if only and name not in only:
                    continue
                if self.late(90):
                    print("SUBVLA film: no time left", flush=True)
                    break
                t0, folder = time.time(), work / name
                shutil.rmtree(folder, ignore_errors=True)
                os.environ["SUBVLA_FLAGS"], os.environ["SUBVLA_SCRIPT_FROM_M"] = self.flags(*more, *NEW), "1.6" if more else ""
                b.more_env = {"SUBVLA_FILM": str(folder), "SUBVLA_VIEW": shot}
                try:
                    r = b.run({"key": name, "controller": who, "run": 1, "suite": "mission_v1", "arm": "both", "id": case["id"], "seed": 11}, case, 90)
                    g = exam.grade_world("mission_v1", case, r, self.scoring, self.boxes)
                    row = {"shot": shot, "controller": who, "hybrid": bool(more), "ok": g["ok"], "ending": g["ending"], "rules": g["rules"], "steps_done": g["steps_done"], "rejected": r["plans_rejected"],
                           "script_took_over": bool((r["help"] or {}).get("script_took_over")), "sim_s": g["sim_s"], "events": [e for e in r["events"] if e["kind"] == "say"]}
                    encode(folder, self.a.out / "film" / name)
                except Exception as e:
                    row = {"shot": shot, "error": f"{type(e).__name__}: {str(e)[:200]}"}
                shutil.rmtree(folder, ignore_errors=True)
                rows[name] = {**row, "wall_s": round(time.time() - t0, 1)}
                old.parent.mkdir(parents=True, exist_ok=True)
                old.write_text(json.dumps(rows, indent=1))
                print("SUBVLA FILM", name, json.dumps(rows[name]), flush=True)
        finally:
            b.close()


def encoder():
    """ffmpeg out of the Python package imageio-ffmpeg."""
    for py in (H.PY, str(ROOT / "results/tools/film/bin/python")):
        if Path(py).exists():
            get = [py, "-c", "import imageio_ffmpeg as i; print(i.get_ffmpeg_exe())"]
            r = subprocess.run(get, capture_output=True, text=True)
            if r.returncode and py == H.PY:
                subprocess.run([str(Path(py).with_name("uv")), "pip", "install", "-q", "--python", py, "imageio-ffmpeg"], check=True)
                r = subprocess.run(get, capture_output=True, text=True, check=True)
            return r.stdout.strip()
    raise RuntimeError("no ffmpeg")


def encode(folder, dest):
    dest.mkdir(parents=True, exist_ok=True)
    exe, common = encoder(), ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium"]
    for name, rate, kind, crf in (("wide", 25, "jpg", 19), ("chase", 25, "jpg", 19), ("robot", 5, "png", 14)):
        subprocess.run([exe, "-y", "-loglevel", "error", "-framerate", str(rate), "-i", str(folder / name / f"%05d.{kind}"), *common, "-crf", str(crf), str(dest / f"{name}.mp4")], check=True)
    for name in ("wide", "chase"):                                                 # a few single pictures for a quick look
        n = len(list((folder / name).glob("*.jpg")))
        for k in range(4):
            shutil.copy(folder / name / f"{int((k + 0.6) / 4 * (n - 1)):05d}.jpg", dest / f"look_{name}_{k}.jpg")
    shutil.copy(folder / "log.json", dest / "log.json")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=Path("/workspace/out"))
    p.add_argument("--suites", type=Path, default=Path("/workspace/up/suites"))
    p.add_argument("--orders", type=Path, default=Path("/workspace/up/suites/orders.json"))
    p.add_argument("--frames", type=Path, default=Path("/workspace/frames"))
    p.add_argument("--signal", type=Path, default=Path("/workspace"))
    p.add_argument("--until", type=float)
    p.add_argument("--sim", choices=["gazebo", "toy"], default="gazebo")
    p.add_argument("--few", type=int, help="rehearsal: only this many cases per part")
    p.add_argument("--film", nargs="*", help="only the film: these shots again, or all")
    p.add_argument("--server", nargs="+")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    exam.append, w = show, Work(a)
    if a.film is not None:
        w.film(a.film or None)
        return 0
    code = 0
    for part in (w.valves, w.danger, w.orders):
        code = part()
        w.save()
        if code:
            break
    print("SUBVLA CHECK IS OVER", code, flush=True)
    if code == 0 and not w.late(FILM_NEEDS_S):
        try:
            w.film()
        except Exception as e:
            print("SUBVLA film failed:", type(e).__name__, str(e)[:200], flush=True)
        print("SUBVLA film over, waiting for the laptop's look", flush=True)
        end = time.time() + (FILM_WAIT_S if a.sim == "gazebo" else 0)
        while time.time() < end and not w.late(30) and not (a.signal / "film_ok").exists():
            time.sleep(5)
    return code


if __name__ == "__main__":
    sys.exit(main())
