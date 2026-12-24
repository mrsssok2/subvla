#!/usr/bin/env python3
"""The paid speed test on Vast: rent one RTX 4090, run `vla_box.py box --pilot` (100 steps), fetch the numbers, DELETE the box. Never trains.

  .venv/bin/python scripts/vast_speed_test.py offers                       only looks: live prices, costs nothing
  .venv/bin/python scripts/vast_speed_test.py run --max-inr 45             rents (needs the user's OK, given 2026-12-24 for at most 45 rupees)
  .venv/bin/python scripts/vast_speed_test.py clean                        deletes every box with our label, shows what is left

The box is deleted three times over: at the end of this program (also after an error or Ctrl+C), by a clock inside the box, and by `clean`.
The upload is a small share of the demos: the speed per step does not depend on how many there are.
Key: ~/.config/vastai/vast_api_key (written by the user). It is never printed or uploaded.
"""
import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABEL = "subvla-speed-test"
IMAGE = "pytorch/pytorch:2.7.1-cuda12.6-cudnn9-runtime"     # LeRobot 0.4.2 needs torch < 2.8
HARD_MAX = 45                                   # rupees, the user's OK
DISK = 60                                       # GB
QUERY = "gpu_name=RTX_4090 num_gpus=1 verified=true rentable=true reliability>0.98 direct_port_count>=1 inet_down>300 inet_up>100 cuda_vers>=12.6 disk_space>=70"
BLOCKED = ("CN",)                               # Hugging Face cannot be reached from there (SV-INC-2026-12-24-28)
PATH = "export PATH=/opt/conda/bin:$PATH && "      # an SSH login does not get the search path of the image
NEEDS = "https://huggingface.co/lerobot/smolvla_base/resolve/main/config.json https://pypi.org/simple/lerobot/"
SSH = ["-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=8", "-o", "BatchMode=yes"]


class Stop(Exception):
    """A clear reason to stop."""


def vast(*args, raw=True, check=True):
    if not shutil.which("vastai"):
        raise Stop("the program vastai is missing: python3 -m venv results/tools/vast && results/tools/vast/bin/pip install vastai")
    args = list(args)
    if raw:
        args.insert(args.index("--args") if "--args" in args else len(args), "--raw")        # everything after --args goes into the box
    p = subprocess.run(["vastai", *map(str, args)], capture_output=True, text=True, timeout=90)
    if p.returncode and check:
        raise Stop(f"vastai {args[0]} {args[1]}: exit code {p.returncode}")
    if not raw:
        return p.stdout
    try:
        return json.loads(p.stdout)
    except ValueError:
        if check:
            raise Stop(f"vastai {args[0]} {args[1]}: no JSON") from None
        return None


def network_ok(ports=(25502, 40118, 64926)):
    """Can this laptop reach high port numbers at all? Vast's boxes use them; university and company networks often block them (SV-INC-2026-12-24-32).
    portquiz.net is a public server that answers on every port. Nothing is sent."""
    good = 0
    for port in ports:
        try:
            socket.create_connection(("portquiz.net", port), 8).close()
            good += 1
        except OSError:
            pass
    return good >= 2


def price(offer, gb):
    """Dollars per hour (dph_total holds our disk already, because the search gets --storage), and dollars once for the traffic."""
    hour = offer.get("dph_total", offer.get("dph"))
    if hour is None:
        raise Stop("the offer names no price")
    once = gb * float(offer.get("inet_up_cost") or 0) + (gb + 15) * float(offer.get("inet_down_cost") or 0)     # image and packages about 15 GB
    return float(hour), once


def plan(offers, gb, rate, limit):
    """Cheapest offer and how many minutes of it the limit pays for. rate: rupees per dollar."""
    best = None
    for o in offers:
        if str(o.get("geolocation")).split(",")[-1].strip() in BLOCKED:
            continue
        hour, once = price(o, gb)
        minutes = (limit / rate - once) / hour * 60
        if best is None or minutes > best["minutes"]:
            best = {"offer": o["id"], "gpu": o.get("gpu_name"), "usd_h": round(hour, 4), "inr_h": round(hour * rate, 1), "once_inr": round(once * rate, 1), "minutes": minutes}
    if best is None:
        raise Stop("no offers")
    if best["minutes"] < 30:
        raise Stop(f"the cheapest offer pays for only {best['minutes']:.0f} minutes within {limit} rupees")
    return best | {"minutes": min(best["minutes"] - 5, 60)}     # 5 minutes spare for deleting


def ours(rows):
    return [r["id"] for r in rows if r.get("label") == LABEL]


def delete(ident, tries=6, wait=10):
    """Deletes the box and looks whether it is really gone. Only this one."""
    for i in range(tries):
        try:
            subprocess.run(["vastai", "destroy", "instance", str(ident), "-y"], capture_output=True, text=True, timeout=60)
            if str(ident) not in [str(r["id"]) for r in vast("show", "instances")]:
                return True
        except (Stop, subprocess.TimeoutExpired, TypeError, KeyError):
            pass
        if i < tries - 1:
            time.sleep(wait)
    return False


def paid(out):
    """Rupees of all earlier attempts: the user's OK covers all of them together."""
    f = out / "spent.json"
    return sum(x["inr"] for x in json.loads(f.read_text())) if f.exists() else 0


def note_paid(out, ident, inr):
    f = out / "spent.json"
    f.write_text(json.dumps([*(json.loads(f.read_text()) if f.exists() else []), {"box": ident, "inr": inr}], indent=1))


READY = 600                                     # seconds from renting to login and Hugging Face, else the box goes (user, 2026-12-24)


def login(ident, a, info, until):
    """Waits for the box and logs in. Not in time: give up, waiting costs money (SV-INC-2026-12-24-29)."""
    t0, running = time.time(), None
    while True:
        state = vast("show", "instance", ident, check=False) or {}
        info["status"] = f"{state.get('actual_status')}: {str(state.get('status_msg'))[:200]}"
        if state.get("actual_status") == "running":
            if running is None:
                running = time.time()
                info["load_minutes"] = round((running - t0) / 60, 1)
            info["login"] = []
            for who, port in addresses(state):
                try:
                    r = subprocess.run(["ssh", *SSH, "-i", str(a.key.with_suffix("")), "-p", port, who, "true"], capture_output=True, text=True, timeout=30)
                except subprocess.TimeoutExpired:
                    info["login"].append("no answer")
                    continue
                if r.returncode == 0:
                    return who, port
                info["login"].append(r.stderr.strip()[-200:])
        if time.time() > until:
            raise Stop("the box runs, but the login does not work" if running is not None else "the box is still loading")
        time.sleep(a.poll)


JOB = """cd /workspace && (bash job.sh; echo $? > job.exit) > job.out 2>&1 &
while [ ! -f /workspace/job.exit ]; do
  sleep 20; echo "SUBVLA $(date -u +%T) RAM free MB $(free -m | awk '/Mem/ {print $7}'), GPU $(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader 2>&1 | head -1)"
  echo "SUBVLA STATE $(cat /workspace/subvla/runs/state.json 2>/dev/null)"
  f=$(ls -t /workspace/subvla/runs/*.log /workspace/job.out 2>/dev/null | head -1); echo "$f: $(tail -c 200 $f | tr '\\r\\n' '  ')"
done
tail -c 1500 /workspace/job.out; for f in /workspace/subvla/runs/*.log; do echo "== $f"; tail -c 1500 $f; done
echo "SUBVLA SUMMARY $(tr -d '\\n' < /workspace/subvla/runs/summary.json)"
while sleep 20; do echo "SUBVLA $(date -u +%T) RAM: job ended, results wait here"; echo "SUBVLA STATE $(cat /workspace/subvla/runs/state.json 2>/dev/null)"; done
"""


def summary_in(text):
    """The numbers from the box's own output, for the case that no connection is possible any more."""
    found = re.findall(r"SUBVLA SUMMARY (\{.*\})", text)
    try:
        return json.loads(found[-1]) if found else None
    except ValueError:
        return None


def follow(ssh, left, info, poll, logs, patience=180):
    """Waits for the job. It runs on its own in the box, a broken connection does not end it (SV-INC-2026-12-24-31)."""
    seen = time.time()
    info["lost_connections"] = 0
    while left() > 0:
        try:
            r = ssh("cat /workspace/job.exit 2>/dev/null; true", capture_output=True, text=True, timeout=30)
            ok, text = r.returncode == 0, r.stdout.strip()
        except subprocess.TimeoutExpired:
            ok, text = False, ""
        if ok:
            seen = time.time()
            if text:
                return int(text)
        else:
            info["lost_connections"] += 1
            if summary_in(logs()):              # finished, only the way back is gone
                return "connection lost, job finished"
            if time.time() - seen > patience:
                return "connection lost"
        time.sleep(max(poll, 5))
    return "time limit"


def start_command(minutes, key):
    """What the box runs from its start, as our own program (not Vast's SSH mode: the PyTorch image has no login service, SV-INC-2026-12-24-30).
    First the clock that deletes the box by itself (CONTAINER_ID and CONTAINER_API_KEY come from Vast), then our login service. All output lands in `vastai logs`."""
    script = f"""
(export PATH=/opt/conda/bin:$PATH; sleep {int(minutes * 60)}; pip install -q vastai; while true; do vastai destroy instance $CONTAINER_ID --api-key $CONTAINER_API_KEY -y; sleep 30; done) >/dev/null 2>&1 &
export DEBIAN_FRONTEND=noninteractive
mkdir -p /root/.ssh /run/sshd /workspace; echo '{key}' >> /root/.ssh/authorized_keys; chmod 700 /root/.ssh; chmod 600 /root/.ssh/authorized_keys; chown -R root:root /root/.ssh
for i in 1 2 3 4; do echo "SUBVLA packages, try $i"; [ -x /usr/sbin/sshd ] || (apt-get update -qq && apt-get install -y -qq --no-install-recommends openssh-server) 2>&1 | tail -3; [ -x /usr/sbin/sshd ] && break; sleep 5; done
ssh-keygen -A; echo "SUBVLA login service starts"
/usr/sbin/sshd -D -e -o PasswordAuthentication=no -o PermitRootLogin=prohibit-password; echo "SUBVLA login service ended: $?"; sleep infinity
"""
    return f"echo {base64.b64encode(script.encode()).decode()} | base64 -d | bash"


def addresses(state):
    """The box's own address first, then Vast's relay. Not from `vastai ssh-url`: that keeps the first answer for ever."""
    out = []
    try:
        out.append(("root@" + state["public_ipaddr"].strip(), str(int(state["ports"]["22/tcp"][0]["HostPort"]))))
    except (KeyError, TypeError, IndexError, ValueError, AttributeError):
        pass                                    # not open yet
    if state.get("ssh_host") and state.get("ssh_port"):
        out.append(("root@" + state["ssh_host"], str(state["ssh_port"])))
    return out


def report(info, limit=300):
    """What the numbers mean for the full training."""
    rate, s = info["inr_h"], info["seconds_per_step"]
    fixed = info["setup_hours"] * rate + info["once_inr"]
    left = limit - info["test_inr"]
    rows = []
    for models in (1, 2):
        for steps in (6000, 8000, 12000, 20000):
            cost = fixed + models * (steps * s * 1.05 / 3600 + 0.15) * rate
            rows.append({"models": models, "steps": steps, "hours": round(cost / rate, 1), "inr": round(cost), "fits": cost <= left})
    return {"left_inr": round(left), "rows": rows}


def run(a):
    if not 0 < a.max_inr <= HARD_MAX:
        raise Stop(f"the user's OK covers at most {HARD_MAX} rupees")
    tar = a.tar
    gb = tar.stat().st_size / 1e9
    a.out.mkdir(parents=True, exist_ok=True)
    if paid(a.out) + a.max_inr > HARD_MAX:
        raise Stop(f"{paid(a.out):.0f} rupees are spent already, the OK covers {HARD_MAX} for all attempts together")
    if ours(vast("show", "instances")):
        raise Stop("a box of ours exists already: first `clean`")
    if "FAKE_DIR" not in os.environ and not network_ok():
        raise Stop("this network blocks high port numbers: no box could be reached, nothing is rented")
    p = plan(vast("search", "offers", QUERY, "--storage", DISK, "-o", "dph"), gb, a.inr_per_usd, a.max_inr)
    print(f"live price ₹{p['inr_h']}/h plus about ₹{p['once_inr']} traffic; at most {p['minutes']:.0f} minutes, at most ₹{a.max_inr}", flush=True)
    t0, ident, info = time.time(), None, {**p, "result": "NOT COMPLETE", "max_inr": a.max_inr}
    left = lambda: p["minutes"] * 60 - (time.time() - t0)
    try:
        made = vast("create", "instance", p["offer"], "--image", IMAGE, "--disk", DISK, "--label", LABEL, "--env", "-p 22:22", "--cancel-unavail",
                    "--entrypoint", "bash", "--args", "-c", start_command(p["minutes"] + 3, a.key.read_text().strip()))
        ident = made["new_contract"]
        print(f"box {ident} rented", flush=True)
        key = ["-i", str(a.key.with_suffix(""))]
        who, port = login(ident, a, info, t0 + READY)
        info["start_minutes"] = round((time.time() - t0) / 60, 1)
        test = "import sys, urllib.request as u; [u.urlopen(x, timeout=20).read(100) for x in sys.argv[1:]]"
        r = subprocess.run(["ssh", *SSH, *key, "-p", port, who, f"{PATH}python3 -c '{test}' {NEEDS} && mkdir -p /workspace"], capture_output=True, text=True,
                           timeout=max(30, t0 + READY - time.time()))
        if r.returncode:
            info["network_error"] = r.stderr.strip()[-400:]
            raise Stop("the box cannot reach Hugging Face or PyPI")
        t1 = time.time()
        if subprocess.run(["scp", *SSH, *key, "-P", port, str(tar), f"{who}:/workspace/subvla_upload.tar"], timeout=max(5, left())).returncode:
            raise Stop("the upload failed")
        info["upload_minutes"] = round((time.time() - t1) / 60, 1)
        want = a.sha256
        rest = a.max_inr - (time.time() - t0) / 3600 * p["inr_h"] - p["once_inr"]
        work = (f"{PATH}cd /workspace && echo '{want}  subvla_upload.tar' | sha256sum -c && tar -xf subvla_upload.tar && mkdir -p subvla && tar -xf code.tar -C subvla && cd subvla && "
                f"python3 scripts/vla_box.py box --model camera_sonar --inr-per-hour {p['inr_h']} --max-inr {rest:.0f} --pilot")
        ssh = lambda cmd, **k: subprocess.run(["ssh", *SSH, *key, "-p", port, who, cmd], **k)
        both = {"job.sh": work, "watch.sh": JOB}
        put = " && ".join(f"echo {base64.b64encode(t.encode()).decode()} | base64 -d > /workspace/{n}" for n, t in both.items())
        if ssh(f"{put} && (setsid nohup bash /workspace/watch.sh > /proc/1/fd/1 2>&1 < /dev/null &)", timeout=60).returncode:        # into the box's own output: `vastai logs` keeps it
            raise Stop("the job could not be started")
        code = follow(ssh, left, info, a.poll, lambda: vast("logs", ident, "--tail", 50, raw=False, check=False))
        got = a.out / f"box_{ident}"
        got.mkdir(exist_ok=True)
        for what in ("json", "log"):            # also after a failure: they say why
            subprocess.run(["scp", "-r", *SSH, *key, "-P", port, f"{who}:/workspace/subvla/runs/*.{what}", str(got)], timeout=60)
        info["exit_code"] = code
        info["result"] = "OK" if code == 0 else "FAILED"
        if code == 0 and (got / "summary.json").exists():
            info["seconds_per_step"] = json.loads((got / "summary.json").read_text())["seconds_per_step"]
    except subprocess.TimeoutExpired:
        info["result"] = "STOPPED: time limit"
    except Stop as e:
        info["result"] = f"STOPPED: {e}"
    except KeyboardInterrupt:
        info["result"] = "STOPPED by the user"
    finally:
        for name, more in (("box", []), ("host", ["--daemon-logs"])) if ident is not None else ():
            try:                                # free, and the only way to see what went wrong inside
                (a.out / f"{name}_{ident}.log").write_text(vast("logs", ident, "--tail", 300, *more, raw=False, check=False))
            except (Stop, subprocess.TimeoutExpired):
                pass
        inside = summary_in((a.out / f"box_{ident}.log").read_text()) if (a.out / f"box_{ident}.log").exists() else None
        if inside:
            info["inside"] = inside
            if "seconds_per_step" in inside and "seconds_per_step" not in info:
                info |= {"seconds_per_step": inside["seconds_per_step"], "result": "OK, numbers from the box's log"}
        boxes = [ident] if ident is not None else ours(vast("show", "instances", check=False) or [])
        info["deleted"] = all([delete(i) for i in boxes])
        info["minutes_rented"] = round((time.time() - t0) / 60, 1)
        info["test_inr"] = round(info["minutes_rented"] / 60 * p["inr_h"] + p["once_inr"], 1)
        if "seconds_per_step" in info:
            info["full_run"] = report(info | {"setup_hours": 0.6})
        if ident is not None:
            note_paid(a.out, ident, info["test_inr"])
        (a.out / "speed_test.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))
    if not info["deleted"]:
        print("\n!!! THE BOX MAY STILL BE RUNNING: delete it at https://cloud.vast.ai/instances/ !!!")
    return 0 if info["result"].startswith("OK") and info["deleted"] else 1


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["offers", "run", "clean"])
    p.add_argument("--tar", type=Path, default=ROOT / "results/upload_speed_test/subvla_upload.tar")
    p.add_argument("--sha256", default="")
    p.add_argument("--max-inr", type=float, default=0)
    p.add_argument("--inr-per-usd", type=float, default=84.0, help="about 360 rupees for 4.31 dollars (user)")
    p.add_argument("--key", type=Path, default=ROOT / "results/tools/vast_key.pub")
    p.add_argument("--out", type=Path, default=ROOT / "results/speed_test")
    p.add_argument("--poll", type=float, default=10)
    a = p.parse_args()
    os.environ["PATH"] += f":{ROOT / 'results/tools/vast/bin'}"      # own environment for the Vast program: python3 -m venv, pip install vastai
    try:
        if a.what == "offers":
            for o in sorted(vast("search", "offers", QUERY, "--storage", DISK, "-o", "dph"), key=lambda o: price(o, 0.3)[0])[:5]:
                hour, once = price(o, 0.3)
                print(f"offer {o['id']}: ${hour:.3f}/h = ₹{hour * a.inr_per_usd:.0f}/h, traffic about ₹{once * a.inr_per_usd:.1f}, {o.get('geolocation')}, reliability {o.get('reliability2', o.get('reliability'))}")
            return 0
        if a.what == "clean":
            gone = [(i, delete(i)) for i in ours(vast("show", "instances"))]
            print("deleted:", gone or "nothing of ours was there")
            return 0 if all(g for _, g in gone) else 1
        return run(a)
    except Stop as e:
        print(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
