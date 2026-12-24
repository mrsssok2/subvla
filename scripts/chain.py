#!/usr/bin/env python3
"""A night of several steps with one command: scripts/run_night.sh NIGHT. Steps and limits: config/nights.yaml.

A failed step stops only the steps that need it. Finished steps are not repeated by the next start (unless the code changed or --again STEP).
Always leaves results/nights/NIGHT/SUMMARY.md and summary.json.
"""
import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CODE = ("subvla_core", "scripts", "config", "unity", "third_party", "ros2_ws/src")


def code_id(root):
    h = hashlib.sha256()
    for d in CODE:
        for f in sorted((root / d).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.name != "nights.yaml":
                h.update(str(f.relative_to(root)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:12]


def room(root, windows="/mnt/c"):
    """Reasons not to start anything now."""
    ram = next(int(x.split()[1]) for x in open("/proc/meminfo") if x.startswith("MemAvailable")) / 1e6
    out = [f"only {ram:.1f} GB memory free"] if ram < 2 else []
    if shutil.disk_usage(root).free < 10e9:
        out.append("less than 10 GB free inside WSL")
    if Path(windows).exists() and shutil.disk_usage(windows).free < 20e9:       # the WSL disk is a file on C:, so this counts for every step
        out.append("less than 20 GB free on C:")
    return out


def run_step(step, log, root, seconds):
    """Runs one program. At the time limit: asks it to stop (its own summary gets written), then ends it. Only its own process group."""
    with open(log, "ab") as f:
        p = subprocess.Popen([str(x) for x in step["run"]], cwd=root, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)

        def end():
            for sig, wait in ((signal.SIGINT, 90), (signal.SIGTERM, 20), (signal.SIGKILL, 10)):
                try:
                    os.killpg(p.pid, sig)
                    p.wait(wait)
                    return
                except subprocess.TimeoutExpired:
                    pass
                except ProcessLookupError:
                    p.wait()
                    return
        try:
            return p.wait(seconds), None
        except subprocess.TimeoutExpired:
            end()
            return p.returncode, "time limit"
        except BaseException:
            end()
            raise


def passed(step, code, root, started):
    """(ok, why not)"""
    if code != 0:
        return False, f"exit code {code}"
    if step["result"] is None:
        return True, None
    f = root / step["result"]
    if not f.exists() or f.stat().st_mtime < started - 1:
        return False, "left no new summary"
    try:
        s = json.loads(f.read_text())
    except ValueError:
        return False, "its summary is damaged"
    return (True, None) if s.get("ok") is True or s.get("result") == "PASS" else (False, "its summary says not ok")


class Chain:
    def __init__(self, name, plan, root=ROOT, check=room, clock=time.time):
        self.name, self.plan, self.root, self.check, self.clock = name, plan, root, check, clock
        self.out, self.code = root / "results/nights" / name, code_id(root)
        self.out.mkdir(parents=True, exist_ok=True)
        self.state = {}

    def old(self, name):
        try:
            r = json.loads((self.out / f"{name}.json").read_text())
            return r if r["state"] == "done" and r["code"] == self.code else None
        except (OSError, ValueError, KeyError):
            return None

    def go(self, again=()):
        t0, stopped = self.clock(), None
        steps = self.plan["steps"]
        assert all(n in list(steps)[:i] for i, s in enumerate(steps.values()) for n in s["needs"]), "a step needs one that comes later"
        try:
            for name, step in steps.items():
                left = self.plan["hours"] * 3600 - (self.clock() - t0)
                missing = [n for n in step["needs"] if self.state[n]["state"] != "done"]
                fresh = any(self.state[n].get("new") for n in step["needs"])        # an input was made anew
                if (r := self.old(name)) and name not in again and not fresh:
                    self.state[name] = {**r, "new": False}
                    continue
                if missing:
                    self.note(name, "skipped", f"needs {', '.join(missing)}")
                elif left < 60:
                    self.note(name, "skipped", "the night is over")
                elif bad := self.check(self.root):
                    self.note(name, "skipped", "; ".join(bad))
                else:
                    self.state[name] = {"state": "running"}
                    self.write("running")
                    print(f"{name}: started", flush=True)
                    t = self.clock()
                    code, cut = run_step(step, self.out / f"{name}.log", self.root, min(left, step["hours"] * 3600))
                    ok, why = (False, cut) if cut else passed(step, code, self.root, t)
                    self.note(name, "done" if ok else "failed", why, round((self.clock() - t) / 60, 1))
                print(f"{name}: {self.state[name]['state']} {self.state[name].get('why') or ''}", flush=True)
        except KeyboardInterrupt:
            stopped = "stopped by the user"
        finally:
            for name in steps:
                if self.state.get(name, {}).get("state") in (None, "running"):
                    self.state[name] = {"state": "not run", "why": stopped or "unexpected end"}
            self.write(stopped)
        return all(s["state"] == "done" for s in self.state.values())

    def note(self, name, state, why=None, minutes=None):
        r = self.state[name] = {"state": state, "why": why, "minutes": minutes, "code": self.code, "new": True}
        (self.out / f"{name}.json").write_text(json.dumps(r))

    def write(self, stopped=None):
        ok = all(self.state.get(n, {}).get("state") == "done" for n in self.plan["steps"])
        (self.out / "summary.json").write_text(json.dumps({"ok": ok, "stopped": stopped, "code": self.code, "steps": self.state}, indent=1))
        lines = [f"# {self.name}: {'OK' if ok else 'NOT COMPLETE'}" + (f" ({stopped})" if stopped else ""), "", "| Step | State | Why | Minutes | Details |", "|---|---|---|---|---|"]
        for n, s in self.plan["steps"].items():
            r = self.state.get(n, {"state": "waiting"})
            lines.append(f"| {n} | {r['state']} | {r.get('why') or ''} | {r.get('minutes') or ''} | {str(Path(s['result']).parent) + '/SUMMARY.md' if s['result'] else f'{n}.log'} |")
        lines += ["", "Next: " + ("the next stage in `docs/runbook.md`" if ok else f"look at the log of the failed step, then `scripts/run_night.sh {self.name}` again (finished steps are kept)")]
        (self.out / "SUMMARY.md").write_text("\n".join(lines) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    plans = yaml.safe_load((ROOT / "config/nights.yaml").read_text())
    p.add_argument("night", choices=list(plans))
    p.add_argument("--again", action="append", default=[], help="run this step again even if it is done")
    a = p.parse_args()
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        sys.exit("the machine lock is not held: scripts/run_night.sh")
    if unknown := set(a.again) - set(plans[a.night]["steps"]):
        sys.exit(f"unknown steps: {sorted(unknown)}")
    c = Chain(a.night, plans[a.night])
    ok = c.go(a.again)
    print((c.out / "SUMMARY.md").read_text())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
