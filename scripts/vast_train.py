#!/usr/bin/env python3
"""The full training on one rented box, with a rupee cap over everything spent so far. The laptop side; vla_run.py is the box side.

  .venv/bin/python scripts/vast_train.py pack results/dataset          -> results/upload_train (needs committed code)
  .venv/bin/python scripts/vast_train.py plan                          only looks: live offers, what fits under the cap. Costs nothing
  .venv/bin/python scripts/vast_train.py run --max-total-inr 250       rents. Refused while APPROVED below is None (the user's yes)
  .venv/bin/python scripts/vast_train.py run ... --resume              continues from the newest checkpoints on this laptop, on a new box
Order: rent (not in China) - login and Hugging Face within 10 minutes - speed on 12 demos while the big upload runs - projection. If the smallest useful
training does not fit under the cap: delete the box, report. Otherwise train, and bring a small checkpoint home every few minutes.
The box is deleted at the end and after every failure (here, by a clock in the box, and by `vast_speed_test.py clean`).
"""
import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import vast_speed_test as V  # noqa: E402
from scripts.vla_box import CODE, MODELS, Stop as BoxStop, sha  # noqa: E402

APPROVED = 250                      # user's yes, 2026-12-24: up to 250 in total, Unity pictures in half the demos, a replacement box under the same cap. Rupees in total that the user has agreed to, with date. None: nothing can be rented
CAP = 250                           # user 2026-12-24: hard cap for everything, speed tests included
FEWEST, MOST = 8000, 12000          # steps per model (docs/training_budget.md)
SPARE_INR = 8                       # for deleting, and for charges that Vast books late
SAVE_S = 300                        # a checkpoint about every 5 minutes
MEASURE_S = 600                     # from the box running to the measured speed
KEEP = 3                            # small checkpoints per model on this laptop, plus the final one (user, 2026-12-24)
DISK_FREE = 20 * 1024**3            # C: below this: stop cleanly (user, 2026-12-24)
QUIET_S = 900                       # no sign of life for this long, neither directly nor through Vast's API: the box goes. A VPN drop alone never (user, 2026-12-24)
GB_IN, GB_OUT = 6.0, 13.0           # traffic: image, packages, base model, data / small checkpoints (ESTIMATE)
SLOWER = 1.10                       # saving, start of the program (ESTIMATE), on top of the measured time per step
FIXED_H = 0.35                      # last checkpoint home over the slow VPN, start of the programs, per run (ESTIMATE)


def money(out):
    f = out / "spent.json"
    return sum(x["inr"] for x in json.loads(f.read_text())) if f.exists() else 0


def hours_for(steps, seconds, models=2):
    return models * steps * seconds * SLOWER / 3600 + FIXED_H


def choose(seconds, hours):
    """Steps per model that fit into the hours, or None if fewer than FEWEST fit."""
    fit = int((hours - FIXED_H) * 3600 / (seconds * SLOWER) / 2 // 500 * 500)
    return None if fit < FEWEST else min(fit, MOST)


class Watch:
    """Contact with the box while the direct connection is down (VPN). Vast's API on port 443 counts as contact (user, 2026-12-24): its log shows the
    sign of life that the box writes every 20 seconds, and what the training is doing."""
    def __init__(self, ident, quiet_s):
        self.ident, self.quiet_s, self.beat, self.state, self.gone, self.looked = ident, quiet_s, None, {}, 0, 0
        self.contact = self.last_direct = time.time()

    def direct(self):
        self.contact = self.last_direct = time.time()
        self.gone = 0

    def look(self):
        """Asks Vast. Returns what it learned, in words."""
        t = time.time()
        try:
            rows = V.vast("show", "instances", check=False)
            text = V.vast("logs", self.ident, "--tail", 60, raw=False, check=False) if isinstance(rows, list) else ""
        except (V.Stop, subprocess.TimeoutExpired, OSError):
            rows = None
        now = time.time()
        if not isinstance(rows, list):          # no internet here at all: that says nothing about the box, and it could not be deleted either
            self.contact += now - max(self.looked, self.contact)
            self.looked = now
            return "Vast does not answer either, waiting for the internet"
        self.looked = now
        self.gone = 0 if any(r["id"] == self.ident and r.get("actual_status") == "running" for r in rows) else self.gone + 1
        beats, states = re.findall(r"SUBVLA (\d\d:\d\d:\d\d) RAM", text), re.findall(r"SUBVLA STATE (\{.*\})", text)
        if beats and beats[-1] != self.beat:
            self.beat, self.contact = beats[-1], t
        for x in states[-1:]:
            try:
                self.state = json.loads(x)
            except ValueError:
                pass
        return f"Vast sees the box: {self.state.get('phase')} {self.state.get('model', '')} step {self.state.get('step', '-')}, sign of life {self.beat} UTC"

    def verdict(self, left_s):
        """Why the box must go although the direct connection is down, or None. A VPN drop alone is never a reason."""
        if left_s < 60:
            return "the money for this run is used up"
        if self.gone >= 3:
            return "the box is gone or stopped"
        if self.state.get("phase") == "stopped" and time.time() - self.last_direct > self.quiet_s:      # until then its last progress may still come home
            return f"the box says: {self.state.get('why')}"
        if time.time() - self.contact > self.quiet_s:
            return "no sign of life from the box, neither directly nor through Vast"
        return None if disk_ok() else "less than 20 GB free on C:"


def save_every(steps):
    return max(1, int(steps // 50 * 50 if steps >= 100 else steps))


def offer(offers, rate, left):
    """The offer with the most hours for the money, traffic included. Not from blocked places."""
    best = None
    for o in offers:
        if str(o.get("geolocation")).split(",")[-1].strip() in V.BLOCKED:
            continue
        hour = float(o.get("dph_total", o.get("dph"))) * rate
        once = (GB_OUT * float(o.get("inet_up_cost") or 0) + GB_IN * float(o.get("inet_down_cost") or 0)) * rate
        hours = (left - once - SPARE_INR) / hour
        if best is None or hours > best["hours"]:
            best = {"offer": o["id"], "place": o.get("geolocation"), "inr_h": round(hour, 1), "traffic_inr": round(once, 1), "hours": round(hours, 2), "reliability": o.get("reliability2", o.get("reliability"))}
    if best is None or best["hours"] <= 0:
        raise V.Stop("no offer fits")
    return best


def pack(data, out, box_args=""):
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *CODE], capture_output=True, text=True, check=True).stdout.strip():
        raise V.Stop("code has changes that are not committed")
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "-o", str(out / "code.tar"), "HEAD", "--", *CODE], check=True)
    for kind in ("mini", "full"):
        with tarfile.open(out / f"{kind}.tar", "w") as t:
            t.add(data / kind, kind)
    (out / "MANIFEST.json").write_text(json.dumps({f: sha(out / f) for f in ("code.tar", "mini.tar")}))
    (out / "full.sha").write_text(sha(out / "full.tar"))
    print({f.name: f"{f.stat().st_size / 1e6:.0f} MB" for f in sorted(out.iterdir())})


class Link:
    """Files to and from the box. Broken transfers go on where they stopped."""
    def __init__(self, key, who, port):
        self.key, self.who, self.port = ["-i", str(key.with_suffix(""))], who, port

    def ssh(self, cmd, timeout=30, **k):
        return subprocess.run(["ssh", *V.SSH, *self.key, "-p", self.port, self.who, cmd], timeout=timeout, **k)

    def ask(self, cmd, timeout=30):
        """The answer, or None if the connection failed."""
        try:
            r = self.ssh(cmd, timeout, capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            return None
        return None if r.returncode == 255 else r.stdout.strip()

    def start_put(self, src, name, want):
        """Uploads in the background, until the sha256 on the box is right."""
        me = " ".join(["ssh", *V.SSH, *self.key, "-p", self.port, self.who])
        script = (f"for i in $(seq 400); do n=$({me} 'stat -c %s /workspace/{name}.part 2>/dev/null || echo 0') && tail -c +$((n+1)) '{src}' | {me} 'cat >> /workspace/{name}.part'; "
                  f"{me} 'cd /workspace && [ $(stat -c %s {name}.part) -ge {src.stat().st_size} ] && (echo \"{want}  {name}.part\" | sha256sum -c && mv {name}.part {name} || rm {name}.part)' && "
                  f"{me} 'test -f /workspace/{name}' && exit 0; sleep 5; done; exit 1")
        return subprocess.Popen(["bash", "-c", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def get(self, remote, dest, size, want, timeout):
        """One try to fetch (the rest of) a file. True when it is here and its sha256 is right."""
        part = dest.with_name(dest.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        if have < size:
            with open(part, "ab") as f:
                try:
                    self.ssh(f"tail -c +{have + 1} {remote}", timeout, stdout=f, stderr=subprocess.DEVNULL)
                except subprocess.TimeoutExpired:
                    pass
        if part.stat().st_size < size:
            return False
        if sha(part) != want:
            part.unlink()
            return False
        part.rename(dest)
        return True


def local(out, model):
    """The newest small checkpoint on this laptop: (step, file)."""
    found = sorted((out / "light").glob(f"{model}_*.tar"))
    return (int(found[-1].stem.rsplit("_", 1)[1]), found[-1]) if found else (0, None)


def tidy(folder, model, final):
    """Keeps the last KEEP checkpoints of a model, and the final one besides."""
    rest = [f for f in sorted(folder.glob(f"{model}_*.tar")) if int(f.stem.rsplit("_", 1)[1]) != final]
    for old in rest[:-KEEP]:
        old.unlink()


def disk_ok(path=Path("/mnt/c")):
    return shutil.disk_usage(path).free >= DISK_FREE


def which(here, parts, final):
    """Which of a model's checkpoints on the box to fetch: the final one at once, otherwise first finish the one that is half here. On a slow line
    (0.4 MB/s over the VPN) a new one appears before the old one is home; always taking the newest would never finish any."""
    newest = here[-1]
    if final is not None and newest == final:
        return newest
    return next((s for s in here if s in parts), newest)


def on_box(link):
    """The newest small checkpoint of every model on the box: {model: step}."""
    names = (link.ask("ls /workspace/subvla/runs/light 2>/dev/null") or "").split()
    steps = {}
    for m, s in (n[:-4].rsplit("_", 1) for n in names if n.endswith(".tar")):
        steps[m] = max(int(s), steps.get(m, 0))
    return steps


def fetch(link, out, final, patience=240):
    """Brings a checkpoint of every model home."""
    lines = link.ask("cd /workspace/subvla/runs/light 2>/dev/null && for f in *.tar; do echo \"$f $(stat -c %s $f) $(cat ${f%.tar}.sha)\"; done")
    if not lines:
        return
    there = {}
    for name, size, want in (x.split() for x in lines.splitlines() if len(x.split()) == 3):
        model, step = name[:-4].rsplit("_", 1)
        there.setdefault(model, {})[int(step)] = (name, int(size), want)
    for model, files in there.items():
        parts = {int(f.name.split(".")[0].rsplit("_", 1)[1]) for f in (out / "light").glob(f"{model}_*.part")}
        name, size, want = files[which(sorted(files), parts, final)]
        dest = out / "light" / name
        for f in (out / "light").glob(f"{model}_*.part"):
            if f.name != name + ".part":
                f.unlink()                      # half of an older one
        if model in MODELS and not dest.exists() and link.get(f"/workspace/subvla/runs/light/{name}", dest, size, want, patience):
            print(time.strftime("%H:%M:%S"), "checkpoint is home:", name, flush=True)
            tidy(out / "light", model, final)


def run(a):
    if APPROVED is None and not a.pretend:
        raise V.Stop("the user has not agreed to the training yet: nothing is rented")
    if a.max_total_inr > (CAP if a.pretend else min(CAP, APPROVED)):
        raise V.Stop("more than the user's cap")
    out, up = a.out, a.upload
    (out / "light").mkdir(parents=True, exist_ok=True)
    if not disk_ok():
        raise V.Stop("less than 20 GB free on C:")
    if V.ours(V.vast("show", "instances")):
        raise V.Stop("a box of ours exists already: first `vast_speed_test.py clean`")
    if not a.pretend and not V.network_ok():
        raise V.Stop("this network blocks high port numbers: no box could be reached, nothing is rented")
    left_inr = a.max_total_inr - money(a.spent)
    before = json.loads((out / "summary.json").read_text()).get("steps") if a.resume and (out / "summary.json").exists() else None
    if a.resume and not before:
        raise V.Stop("nothing to continue: no earlier training here")
    if not a.resume and any((out / "light").iterdir()):
        raise V.Stop(f"{out}/light holds checkpoints already: use --resume or another --out")
    have = [local(out, m) for m in MODELS] if a.resume else [(0, None)] * 2
    p = offer(V.vast("search", "offers", V.QUERY + " duration>=1", "--storage", V.DISK, "-o", "dph"), a.inr_per_usd, left_inr)
    print(f"box in {p['place']}: ₹{p['inr_h']}/h + about ₹{p['traffic_inr']} traffic; ₹{left_inr:.0f} left of ₹{a.max_total_inr}, that is {p['hours']} h", flush=True)
    info, ident, puts, t0 = {**p, "result": "NOT COMPLETE", "resumed_from": [s for s, _ in have], **({"steps": before} if before else {})}, None, [], time.time()
    left = lambda: p["hours"] * 3600 - (time.time() - t0)
    try:
        made = V.vast("create", "instance", p["offer"], "--image", V.IMAGE, "--disk", V.DISK, "--label", V.LABEL, "--env", "-p 22:22", "--cancel-unavail",
                      "--entrypoint", "bash", "--args", "-c", V.start_command(p["hours"] * 60 + 3, a.key.read_text().strip()))
        ident = made["new_contract"]
        print(f"box {ident} rented", flush=True)
        link = Link(a.key, *V.login(ident, a, info, t0 + V.READY))
        t1 = time.time()
        test = "import sys, urllib.request as u; [u.urlopen(x, timeout=20).read(100) for x in sys.argv[1:]]"
        if link.ssh(f"{V.PATH}python3 -c '{test}' {V.NEEDS} && mkdir -p /workspace", max(30, t0 + V.READY - time.time())).returncode:
            raise V.Stop("the box cannot reach Hugging Face or PyPI")
        for f in ("code.tar", "mini.tar", "MANIFEST.json"):
            if link.start_put(up / f, f, sha(up / f)).wait(max(30, t1 + MEASURE_S - time.time())):
                raise V.Stop(f"uploading {f} failed")
        work = (f"{V.PATH}cd /workspace && mkdir -p subvla && tar -xf code.tar -C subvla && tar -xf mini.tar && cd subvla && python3 scripts/vla_run.py {a.box_args}")
        write = " && ".join(f"echo {base64.b64encode(t.encode()).decode()} | base64 -d > /workspace/{n}" for n, t in {"job.sh": work, "watch.sh": V.JOB}.items())
        if link.ssh(f"{write} && (setsid nohup bash /workspace/watch.sh > /proc/1/fd/1 2>&1 < /dev/null &)", 60).returncode:
            raise V.Stop("the job could not be started")
        info["ready_minutes"] = round((time.time() - t0) / 60, 1)
        puts.append(link.start_put(up / "full.tar", "full.tar", (up / "full.sha").read_text()))
        for m, (s, f) in zip(MODELS, have):
            if f:
                puts.append(link.start_put(f, f"resume_{m}.tar", sha(f)))
        seen, unpacked, told, said, watch = time.time(), False, None, 0, Watch(ident, a.quiet_s)
        while True:
            text = link.ask("cat /workspace/subvla/runs/state.json 2>/dev/null; true")
            if text is None:
                info["lost_connections"] = info.get("lost_connections", 0) + 1
                if time.time() - watch.looked > a.quiet_s / 20:
                    words = watch.look()
                    if time.time() - said > min(300, a.quiet_s / 3):
                        said = time.time()
                        print(time.strftime("%H:%M:%S"), f"no direct connection for {(said - seen) / 60:.1f} min (VPN?), downloads pause. {words}", flush=True)
                if why := watch.verdict(left()):
                    raise V.Stop(why)
                time.sleep(a.poll)
                continue
            try:
                state = json.loads(text) if text else {}
            except ValueError:                  # cut off in the middle
                continue
            if said:
                print(time.strftime("%H:%M:%S"), f"connected again after {(time.time() - seen) / 60:.1f} min, downloads go on", flush=True)
            seen, said = time.time(), 0
            watch.direct()
            if state != info.get("state"):
                info["state"] = state
                print(time.strftime("%H:%M:%S"), {k: v for k, v in state.items() if k != "at"}, flush=True)
            if state.get("phase") == "stopped":
                end = time.time() + min(720, left() - 60)       # what it has learned so far comes home first
                while time.time() < end and any(s > local(out, m)[0] for m, s in on_box(link).items()):
                    fetch(link, out, info.get("steps"), max(30, min(240, end - time.time())))
                raise V.Stop(f"the box says: {state.get('why')}")
            if not disk_ok():
                raise V.Stop("less than 20 GB free on C:")
            if left() < 60:
                raise V.Stop("the money for this run is used up")
            if told is None and "seconds_per_step" in state:
                s = info["seconds_per_step"] = state["seconds_per_step"]
                info["measured_after_minutes"] = round((time.time() - t0) / 60, 1)
                if before:                      # the same number as before, because the learning rate is planned over it
                    todo = sum(before - h[0] for h in have)
                    told = before if todo * s * SLOWER / 3600 + FIXED_H <= left() / 3600 else None
                else:
                    told = choose(s, left() / 3600)
                spent = (time.time() - t0) / 3600 * p["inr_h"] + p["traffic_inr"] + money(a.spent)
                info["projection"] = {f"2 x {n}": {"hours": round(hours_for(n, s), 1), "total_inr": round(spent + hours_for(n, s) * p["inr_h"])} for n in (FEWEST, 10000, MOST)}
                print(f"measured: {s} s per step. Projection, everything included: {info['projection']}", flush=True)
                if told is None:
                    raise V.Stop(f"2 x {before or FEWEST} steps do not fit under ₹{a.max_total_inr}: nothing trained")
                info["steps"] = told
                go = {"models": list(MODELS), "steps": told, "save_every": save_every(a.save_s / s), "hours": left() / 3600 - 0.05}
                print("decision:", go, flush=True)
            if told and "go" not in info and link.ask(f"echo '{json.dumps(go)}' > /workspace/go.tmp && mv /workspace/go.tmp /workspace/go.json && echo ok") == "ok":
                info["go"] = go
            if told is None and time.time() - t1 > MEASURE_S:
                raise V.Stop("no speed after 10 minutes")
            if not unpacked and puts and all(x.poll() is not None for x in puts):
                if any(x.returncode for x in puts):
                    raise V.Stop("the upload of the demos failed")
                unpacked = link.ask("cd /workspace && tar -xf full.tar && touch full.READY && echo ok", 300) == "ok"
                info["upload_minutes"] = round((time.time() - t1) / 60, 1)
            fetch(link, out, info.get("steps"), max(30, min(240, left())))
            if state.get("phase") == "done" and all(local(out, m)[0] == info["steps"] for m in MODELS):
                info["result"] = "OK"
                break
            time.sleep(a.poll)
    except (V.Stop, BoxStop) as e:
        info["result"] = f"STOPPED: {e}"
    except subprocess.TimeoutExpired:
        info["result"] = "STOPPED: a command took too long"
    except KeyboardInterrupt:
        info["result"] = "STOPPED by the user"
    finally:
        try:                                    # whatever happens in here, the box goes
            for x in puts:
                if x.poll() is None:
                    x.terminate()
            if ident is not None:
                for name, more in (("box", []), ("host", ["--daemon-logs"])):
                    (out / f"{name}_{ident}.log").write_text(V.vast("logs", ident, "--tail", 2000, *more, raw=False, check=False))
        except Exception as e:
            info["logs"] = type(e).__name__
        finally:
            boxes = [ident] if ident is not None else V.ours(V.vast("show", "instances", check=False) or [])
            info["deleted"] = all([V.delete(i) for i in boxes])
        info["hours_rented"] = round((time.time() - t0) / 3600, 2)
        info["checkpoints_here"] = {m: local(out, m)[0] for m in MODELS}
        if ident is not None:
            info["run_inr"] = round(info["hours_rented"] * p["inr_h"] + p["traffic_inr"], 1)
            V.note_paid(a.spent, ident, info["run_inr"])
        info["total_inr"] = round(money(a.spent), 1)
        (out / "summary.json").write_text(json.dumps(info, indent=1))
        (out / "SUMMARY.md").write_text(f"# Training: {info['result']}\n\n" + "".join(f"- {k}: {v}\n" for k, v in info.items() if k not in ("result", "state")))
    print((out / "SUMMARY.md").read_text())
    if not info["deleted"]:
        print("\n!!! THE BOX MAY STILL BE RUNNING: delete it at https://cloud.vast.ai/instances/ !!!")
    return 0 if info["result"] == "OK" and info["deleted"] else 1


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["pack", "plan", "run"])
    p.add_argument("data", type=Path, nargs="?")
    p.add_argument("--max-total-inr", type=float, default=CAP)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--inr-per-usd", type=float, default=84.0)
    p.add_argument("--upload", type=Path, default=ROOT / "results/upload_train")
    p.add_argument("--out", type=Path, default=ROOT / "results/training")
    p.add_argument("--spent", type=Path, default=ROOT / "results/speed_test", help="folder with spent.json, the ledger of all rentals")
    p.add_argument("--key", type=Path, default=ROOT / "results/tools/vast_key.pub")
    p.add_argument("--poll", type=float, default=10)
    p.add_argument("--quiet-s", type=float, default=QUIET_S)
    p.add_argument("--save-s", type=float, default=SAVE_S)
    p.add_argument("--box-args", default="")
    p.add_argument("--pretend", action="store_true", help="rehearsal: only with the pretend Vast of check_vast_local.py")
    a = p.parse_args()
    os.environ["PATH"] += f":{ROOT / 'results/tools/vast/bin'}"
    if a.pretend and "FAKE_DIR" not in os.environ:
        print("STOP: --pretend is only for rehearsals")
        return 1
    try:
        if a.what == "pack":
            pack(a.data, a.upload)
        elif a.what == "plan":
            offers = V.vast("search", "offers", V.QUERY + " duration>=1", "--storage", V.DISK, "-o", "dph")
            spent = money(a.spent)
            best = offer(offers, a.inr_per_usd, a.max_total_inr - spent)
            print(f"spent so far ₹{spent:.1f}; best offer now: {best}")
            for s in (0.5, 0.7, 0.9, 1.1, 1.3):
                n = choose(s, best["hours"] - 0.25)
                print(f"  if a step takes {s} s:", f"2 x {n} steps, {hours_for(n, s) + 0.25:.1f} h, in total about ₹{spent + best['traffic_inr'] + (hours_for(n, s) + 0.25) * best['inr_h']:.0f}" if n else "does not fit: stop and report")
        else:
            return run(a)
    except V.Stop as e:
        print(f"STOP: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
