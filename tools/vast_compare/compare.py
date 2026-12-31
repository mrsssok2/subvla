#!/usr/bin/env python3
"""The fresh comparison on one rented Vast box. The laptop side; box_setup.sh and box_run.py run on the box.

  compare.py pack                                 prepares the upload (free, no rental). Never contains heldout/, keys or results
  compare.py offers                               credit and live prices (free)
  compare.py smoke   --max-usd 0.75               RENTS: set up, 3 old cases + 1 baseline case, results home, box DELETED
  compare.py compare --max-usd 2.50               RENTS: set up, before -> after -> baseline, results home every minute, box DELETED
  compare.py resume                               the laptop was off or the connection is gone: finds the box again and goes on
  compare.py clean                                deletes our box, shows what is left

Money: never more than --max-usd per rental, and never more than APPROVED_USD in total. If the laptop disappears, the box works on; 30 minutes after its last
case, or when the money for it is used up, it stops itself (results stay on its disk, only the disk costs a little). Every score is also in `vastai logs`, readable over port 443.
Key: ~/.config/vastai/vast_api_key (written by the user), read only by the vastai program. Never printed or uploaded.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from scripts import vast_speed_test as V  # noqa: E402
from scripts.vla_box import sha  # noqa: E402

APPROVED_USD = 1.674                # user: smoke test (2026-12-29, done, $0.424) and the comparison, at most $1.25 (2026-12-30). Dollars in total; None: nothing can be rented
V.LABEL = LABEL = "subvla-compare"
IMAGE = "ros:jazzy-ros-base"
DISK = 50
QUERY = ("gpu_name=RTX_4090 num_gpus=1 verified=true rentable=true reliability>0.98 direct_port_count>=1 inet_down>300 inet_up>100 cuda_vers>=12.6 "
         "disk_space>=60 cpu_cores_effective>=8 cpu_ram>=30 cpu_ghz>=3.0")
GB_IN, GB_OUT = 14.0, 0.2           # traffic: image, Gazebo, PyTorch, base model / results (ESTIMATE)
UP, OUT, SEED1 = ROOT / "results/vast_compare/upload", ROOT / "results/vast_compare", ROOT / "results/dev_suites/seed1"
MODELS = ("camera_sonar_009500", "camera_only_009500")
IDLE_S = 1800
RESERVE_S = 6000                    # an upload that would leave less time than this for the work is given up
MOST_H = 6                          # hours per rental at most, however much the money would pay for
SPARE_S = 600                       # no new case in the last 10 minutes that the money pays for: they are for copying home and deleting
OUT_OF_MONEY = 3                    # box_run.py stopped cleanly between two cases
DELETE_AFTER = (0, OUT_OF_MONEY)    # exit codes of the job after which nothing more is to be done on this box
BROKEN = (15249,)                   # machines whose own Docker does not work ("unknown flag: --runtime", 2026-12-29)
NEEDS = "https://huggingface.co/lerobot/smolvla_base/resolve/main/config.json https://pypi.org/simple/lerobot/ http://packages.ros.org/ros2/ubuntu/dists/noble/InRelease"


def pack():
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "subvla_core", "scripts", "config", "ros2_ws", "third_party", "tools"], capture_output=True, text=True, check=True).stdout.strip():
        raise V.Stop("code has changes that are not committed")
    import yaml
    from subvla_core.speech import Speech
    UP.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", "-o", str(UP / "code.tar"), "HEAD", "--", "subvla_core", "scripts", "config", "ros2_ws", "third_party", "tools", "tests"], check=True)
    speech, heard = Speech(), json.loads((UP / "heard.json").read_text()) if (UP / "heard.json").exists() else {}      # understood once, then always the same
    try:
        for seed in ("seed1", "seed4251"):
            for f in sorted((ROOT / "results/dev_suites" / seed).glob("*.yaml")):
                for c in yaml.safe_load(f.read_text())["cases"]:
                    if c.get("input") == "spoken" and c["instruction"] not in heard:
                        heard[c["instruction"]] = speech.hear(c["instruction"])
    finally:
        speech.close()
    (UP / "heard.json").write_text(json.dumps(heard))
    with tarfile.open(UP / "suites.tar", "w") as t:
        for seed in ("seed1", "seed4251"):
            t.add(ROOT / "results/dev_suites" / seed, f"suites/{seed}")
        t.add(UP / "heard.json", "suites/heard.json")
    with tarfile.open(UP / "tokenizer.tar", "w") as t:
        t.add(ROOT / "models/smolvlm2_meta", "smolvlm2_meta")
    for m in MODELS:                            # hard link: no second copy on the disk
        (UP / f"{m}.tar").unlink(missing_ok=True)
        os.link(ROOT / f"results/training/light/{m}.tar", UP / f"{m}.tar")
    files = ["code.tar", "suites.tar", "tokenizer.tar", *(f"{m}.tar" for m in MODELS)]
    for f in files:
        with tarfile.open(UP / f) as t:
            if bad := [n for n in t.getnames() if "heldout/" in n or "heldout_v2" in n or n.endswith("heldout") or "api_key" in n]:
                raise V.Stop(f"must not be uploaded: {bad[:3]}")
    (UP / "MANIFEST.json").write_text(json.dumps({"files": {f: sha(UP / f) for f in files}, "models": {m: sha(ROOT / f"models/vla/{m}/pretrained_model/model.safetensors") for m in MODELS}}, indent=1))
    print({f: f"{(UP / f).stat().st_size / 1e6:.1f} MB" for f in files}, "| spoken orders:", len(heard))


def spent():
    f = OUT / "spent.json"
    return sum(x["usd"] for x in json.loads(f.read_text())) if f.exists() else 0.0


def note(ident, what, usd):
    f = OUT / "spent.json"
    rows = [r for r in (json.loads(f.read_text()) if f.exists() else []) if r["box"] != ident]
    f.write_text(json.dumps([*rows, {"box": ident, "what": what, "usd": round(usd, 3), "note": "worked out from price x time"}], indent=1))


def choose(offers, usd, most_h):
    """The cheapest allowed box: dollars per hour, traffic once, hours that the money pays for."""
    best = None
    for o in offers:
        if str(o.get("geolocation")).split(",")[-1].strip() in V.BLOCKED or o.get("machine_id") in BROKEN:
            continue
        hour = float(o.get("dph_total", o.get("dph")))
        once = GB_IN * float(o.get("inet_down_cost") or 0) + GB_OUT * float(o.get("inet_up_cost") or 0)
        row = {"offer": o["id"], "place": o.get("geolocation"), "cpu": o.get("cpu_name"), "usd_h": round(hour, 4), "traffic_usd": round(once, 3), "hours": round(min(most_h, (usd - once) / hour - 0.05), 2)}
        if best is None or row["usd_h"] * most_h + row["traffic_usd"] < best["usd_h"] * most_h + best["traffic_usd"]:
            best = row
    if best is None or best["hours"] < 0.5:
        raise V.Stop("no box pays off within the limit")
    return best


def start_command(hours, key):
    """The box's own first program: a clock that STOPS the box (disk kept), then our login service. Its output is what `vastai logs` shows."""
    script = f"""
mkdir -p /root/.ssh /run/sshd /workspace/up /workspace/out; echo '{key}' >> /root/.ssh/authorized_keys; chmod 700 /root/.ssh; chmod 600 /root/.ssh/authorized_keys; chown -R root:root /root/.ssh
export DEBIAN_FRONTEND=noninteractive
for i in 1 2 3 4; do [ -x /usr/sbin/sshd ] || (apt-get update -qq && apt-get install -y -qq --no-install-recommends openssh-server python3-venv rsync curl) 2>&1 | tail -2; [ -x /usr/sbin/sshd ] && break; sleep 5; done
(python3 -m venv /opt/va && /opt/va/bin/pip install -q vastai) >/dev/null 2>&1
if [ -f /workspace/end ]; then echo $(( $(date +%s) + 1500 )) > /workspace/end; touch -c /workspace/job.exit      # started again only to fetch the results: 25 minutes
else echo $(( $(date +%s) + {int(hours * 3600)} )) > /workspace/end; fi
(
  while true; do sleep 20; n=$(date +%s); d=/workspace/job.exit
    if [ $n -gt $(cat /workspace/end) ] || {{ [ -f $d ] && [ $(( n - $(stat -c %Y $d) )) -gt {IDLE_S} ]; }}; then [ -f $d ] || echo 124 > $d; tries=$((${{tries:-0}} + 1)); how=stop; yes=; [ $tries -gt 8 ] && how=destroy && yes=-y      # still alive after 8 minutes of stopping: delete
      echo "SUBVLA the box ends itself: $how"; /opt/va/bin/vastai $how instance $CONTAINER_ID $yes --api-key $CONTAINER_API_KEY 2>&1 | tail -1 | cut -c1-60; sleep 60; fi
  done ) &
ssh-keygen -A >/dev/null; echo "SUBVLA login service starts"
/usr/sbin/sshd -D -e -o PasswordAuthentication=no -o PermitRootLogin=prohibit-password; sleep infinity
"""
    return f"echo {base64.b64encode(script.encode()).decode()} | base64 -d | bash"


def job(what):
    return f"""cd /workspace && rm -f job.exit && echo {what} > what
beat() {{ while sleep 20; do echo "SUBVLA $(date -u +%T) RAM free MB $(free -m | awk '/Mem/ {{print $7}}'), GPU $(nvidia-smi --query-gpu=memory.used,utilization.gpu,temperature.gpu --format=csv,noheader 2>&1 | head -1)"; done; }}
beat & b=$!
mkdir -p subvla out && python3 - <<'P'
import hashlib, json, sys
m = json.load(open("up/MANIFEST.json"))["files"]
bad = [f for f, h in m.items() if hashlib.sha256(open("up/" + f, "rb").read()).hexdigest() != h]
sys.exit(f"upload damaged: {{bad}}" if bad else 0)
P
[ $? = 0 ] && tar -xf up/code.tar -C subvla && tar -xf up/suites.tar -C up && bash subvla/tools/vast_compare/box_setup.sh && (cd subvla && python3 tools/vast_compare/box_run.py {what} --until $(( $(cat /workspace/end) - {SPARE_S} )))
c=$?; kill $b; echo $c > job.exit; echo "SUBVLA JOB ENDED $c"
"""


def home(ident):
    """Results of one box. Never mixed with those of another: that would not be a fair comparison."""
    return OUT / f"box_{ident}"


class Box:
    def __init__(self, a, ident, who, port):
        self.a, self.ident, self.who, self.port = a, ident, who, port
        self.ssh = ["ssh", *V.SSH, "-i", str(a.key.with_suffix("")), "-p", str(port)]

    def do(self, cmd, timeout=40):
        """Output, or None without a connection."""
        try:
            r = subprocess.run([*self.ssh, self.who, cmd], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        return None if r.returncode == 255 else r.stdout.strip()

    def copy(self, src, dest, timeout):
        """rsync goes on where a broken transfer stopped."""
        try:
            return subprocess.run(["rsync", "-a", "--partial", "--timeout=30", "-e", " ".join(self.ssh), *src, dest], capture_output=True, timeout=timeout).returncode == 0
        except subprocess.TimeoutExpired:
            return False

    def fetch(self, timeout=120):
        home(self.ident).mkdir(parents=True, exist_ok=True)
        return self.copy([f"{self.who}:/workspace/out/"], f"{home(self.ident)}/", timeout)


def from_logs(ident):
    """Scores out of Vast's log (port 443), for the case that no direct connection works."""
    text = V.vast("logs", ident, "--tail", 5000, raw=False, check=False)
    rows = {}
    for part, x in re.findall(r"SUBVLA EP (\w+) (\{.*\})", text):
        try:
            rows[part, json.loads(x)["key"]] = x
        except ValueError:
            pass
    if rows:
        (OUT / f"from_logs_{ident}.jsonl").write_text("".join(f'{{"part": "{p}", "record": {x}}}\n' for (p, _), x in rows.items()))
    return len(rows), "SUBVLA JOB ENDED" in text


def count(ident):
    return {p.parent.parent.name: p.read_bytes().count(b"\n") for p in sorted(home(ident).glob("*/*/episodes.jsonl"))}


def follow(a, box, info):
    """Copies results home every minute until the job is over. True: everything is here."""
    end, told, lost = info["ends"], None, 0
    while time.time() < end:
        code = box.do("cat /workspace/job.exit 2>/dev/null; true")
        ok = code is not None and box.fetch()
        if ok:
            lost = 0
            now = (count(box.ident), (box.do("tail -n 40 /workspace/job.out | grep SUBVLA | grep -v RAM | tail -n 1 | cut -c1-200") or ""))
            if now != told:
                told = now
                print(time.strftime("%H:%M:%S"), now[0] or "", now[1], flush=True)
            if code:
                info["job_exit"] = int(code)
                return box.fetch()
        else:
            lost += 1
            if lost % 5 == 1:
                try:
                    n, over = from_logs(box.ident)
                    print(time.strftime("%H:%M:%S"), f"no direct connection (VPN?). The box works on; {n} scores saved from Vast's log{', job is over' if over else ''}", flush=True)
                except (V.Stop, subprocess.TimeoutExpired, OSError):
                    print(time.strftime("%H:%M:%S"), "no internet, waiting", flush=True)
        time.sleep(a.every)
    return False


def finish(box, info, all_here):
    """Deletes the box only when everything is home."""
    try:
        (OUT / f"box_{box.ident}.log").write_text(V.vast("logs", box.ident, "--tail", 5000, raw=False, check=False))
    except (V.Stop, subprocess.TimeoutExpired):
        pass
    note(box.ident, info["what"], (time.time() - info["began"]) / 3600 * info["usd_h"] + info["traffic_usd"])
    if not all_here or (info["what"] != "smoke" and info.get("job_exit") not in DELETE_AFTER):
        print("cases home:", count(box.ident), "| job ended with", info.get("job_exit"))
        print("\n!!! NOT everything is done or home, the box is NOT deleted. Go on with: compare.py resume  (or delete it: compare.py clean) !!!")
        return 1
    if info.get("job_exit") == OUT_OF_MONEY:
        print("THE MONEY LIMIT IS REACHED: stopped cleanly between two cases. The rest can be done later")
    gone = V.delete(box.ident)
    print("cases home:", count(box.ident), f"in {home(box.ident)}", "| box deleted:", gone, "| spent in total, worked out: $%.2f" % spent())
    if not gone:
        print("\n!!! THE BOX MAY STILL BE RUNNING: delete it at https://cloud.vast.ai/instances/ !!!")
    s = home(box.ident) / "smoke_summary.json"
    if info["what"] == "smoke" and s.exists():
        print(s.read_text())
    return 0 if gone and info.get("job_exit") == 0 else 1


def network():
    """'VPN', 'direct' or '?': whether Proton's network adapter is up on Windows."""
    try:
        out = subprocess.run(["/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", "-NoProfile", "-Command", "@(Get-NetAdapter -IncludeHidden | ? { $_.Name -match 'Proton' -and $_.Status -eq 'Up' }).Count; 'ok'"],
                             capture_output=True, text=True, timeout=20, cwd="/mnt/c").stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return "?"
    return "?" if "ok" not in out else "VPN" if out[0] not in ("ok", "0") else "direct"


def upload(box, until):
    """Goes on exactly where it stopped (rsync --append-verify), also when the network changes in between. True: everything is there."""
    files = [str(UP / f) for f in ("MANIFEST.json", *json.loads((UP / "MANIFEST.json").read_text())["files"])]
    say = lambda *x: print(time.strftime("%H:%M:%S"), *x, flush=True)
    while time.time() < until:
        net, sent, told = network(), 0, time.time()
        p = subprocess.Popen(["rsync", "-t", "--append-verify", "--timeout=30", "-e", " ".join(box.ssh) + " -o ServerAliveInterval=5 -o ServerAliveCountMax=4", *files, f"{box.who}:/workspace/up/"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        began = time.time()
        while p.poll() is None and time.time() < until:
            time.sleep(3)
            if time.time() - told >= 30:
                try:
                    now = int(re.search(r"rchar: (\d+)", Path(f"/proc/{p.pid}/io").read_text())[1])
                except (OSError, TypeError):
                    continue
                say(f"upload over {net}: read {now / 1e6:.0f} MB, {(now - sent) / (time.time() - told) / 1000:.0f} kB/s (the part already there is only read, not sent)")
                sent, told = now, time.time()
                if (new := network()) != net:
                    say(f"network changed: {net} -> {new}, the upload goes on from where it is")
                    break
        if p.poll() is None:
            p.terminate()
        err = p.communicate()[1]
        if p.returncode == 0:
            return True
        say(f"upload over {net} interrupted after {time.time() - began:.0f} s: {(err.strip().splitlines() or ['-'])[0][:110]}")
        time.sleep(5)
    return False


def timer_works(box):
    """Before anything else: the clock runs on the box, and the box's own key may change this box (the same kind of call as stopping it)."""
    for _ in range(12):                         # the vastai program is installed there during the first minutes
        said = box.do("e() { tr '\\0' '\\n' < /proc/1/environ | sed -n \"s/^$1=//p\"; }; [ -f /workspace/end ] && [ -x /opt/va/bin/vastai ] && "
                      f"/opt/va/bin/vastai label instance $(e CONTAINER_ID) {LABEL} --api-key $(e CONTAINER_API_KEY) 2>&1 | tail -1 | cut -c1-80; echo; echo minutes $(( ($(cat /workspace/end)-$(date +%s))/60 ))", 60)
        if said and re.search(r"label for \d+ set|success", said, re.I) and re.search(r"minutes \d+", said):
            print("self-stop timer on the box: runs,", re.search(r"minutes (\d+)", said)[1], "minutes left; the box's own key works", flush=True)
            return True
        time.sleep(10)
    print("timer check said:", re.sub(r"[0-9a-f]{20,}", "<masked>", said or "nothing"), flush=True)
    return False


def begin(box, info):
    """Timer check, upload, then the job. Leaves enough time for the work (measured: installing takes 3 minutes)."""
    if not timer_works(box):
        raise V.Stop("the self-stop timer of the box is not proven to work")
    if not upload(box, info["ends"] - (1200 if info["what"] == "smoke" else RESERVE_S)):
        raise V.Stop("the upload does not get through in time")
    text = base64.b64encode(job(info["what"]).encode()).decode()
    if box.do(f"echo {text} | base64 -d > /workspace/job.sh && (setsid nohup bash -c 'bash /workspace/job.sh 2>&1 | tee /workspace/job.out > /proc/1/fd/1' > /dev/null 2>&1 < /dev/null &) ; echo ok", 60) != "ok":
        raise V.Stop("the job could not be started")


def checks(a):
    if V.ours(V.vast("show", "instances")):
        raise V.Stop("a box of ours exists already: `resume` or `clean`")
    if not V.network_ok():
        raise V.Stop("this network blocks high port numbers. Switch on Proton VPN and try again; nothing is rented")
    credit = float(V.vast("show", "user").get("credit") or 0)
    print(f"real credit: ${credit:.3f}, limit for this rental: ${a.max_usd:.2f}", flush=True)
    if credit < a.max_usd:
        raise V.Stop(f"credit ${credit:.2f} is less than the limit of ${a.max_usd:.2f}")
    want = json.loads((UP / "MANIFEST.json").read_text())["files"] if (UP / "MANIFEST.json").exists() else None
    if not want or any(sha(UP / f) != h for f, h in want.items()):
        raise V.Stop("the upload is missing or damaged: first `pack`")


def rent(a):
    if APPROVED_USD is None:
        raise V.Stop("the user has not said yes yet: nothing is rented")
    if not 0 < a.max_usd <= APPROVED_USD - spent():
        raise V.Stop(f"limit ${a.max_usd} does not fit: ${APPROVED_USD} approved, ${spent():.2f} spent")
    checks(a)
    # Vast's search shows only a changing part of all offers: a wanted machine must be asked for by its number (2026-12-30)
    offers = [o for m in a.machine or [None] for o in V.vast("search", "offers", QUERY + (f" machine_id={m}" if m else ""), "--storage", DISK, "-o", "dph")]
    p = choose(offers, a.max_usd, 1.5 if a.what == "smoke" else MOST_H)
    print("box:", p, flush=True)
    t0 = time.time()
    info = {**p, "what": a.what, "began": t0, "ends": t0 + p["hours"] * 3600}
    made = V.vast("create", "instance", p["offer"], "--image", IMAGE, "--disk", DISK, "--label", LABEL, "--env", "-p 22:22 -e NVIDIA_DRIVER_CAPABILITIES=all", "--cancel-unavail",
                  "--entrypoint", "bash", "--args", "-c", start_command(p["hours"], a.key.read_text().strip()))
    ident, started = made["new_contract"], False
    try:
        info["box"] = ident
        (OUT / "now.json").write_text(json.dumps(info, indent=1))
        box = Box(a, ident, *V.login(ident, a, info, t0 + V.READY))
        test = "import sys, urllib.request as u; [u.urlopen(x, timeout=20).read(100) for x in sys.argv[1:]]"
        if box.do(f"python3 -c '{test}' {NEEDS} && echo ok", 90) != "ok":
            raise V.Stop("the box cannot reach Hugging Face, PyPI or ROS")
        begin(box, info)
        started = True
        print("job started. The box now works on its own", flush=True)
        return finish(box, info, follow(a, box, info))
    finally:
        if not started:                         # nothing worth keeping on it
            note(ident, a.what, (time.time() - t0) / 3600 * p["usd_h"] + p["traffic_usd"])
            print("box deleted:", V.delete(ident))


def resume(a):
    rows = [r for r in V.vast("show", "instances") if r.get("label") == LABEL]
    if not rows:
        raise V.Stop("no box of ours exists")
    ident, info = rows[0]["id"], json.loads((OUT / "now.json").read_text())
    if rows[0].get("actual_status") != "running":
        n, _ = from_logs(ident)
        print(f"the box has stopped itself; {n} scores from its log are in results/vast_compare. Starting it to fetch the rest (this costs again)", flush=True)
        V.vast("start", "instance", ident, raw=False)
        info["ends"] = time.time() + 1200
    box = Box(a, ident, *V.login(ident, a, info, time.time() + 1800))
    if box.do("test -f /workspace/job.sh || echo new") == "new":               # the laptop side stopped before the job had begun
        try:
            begin(box, info)
        except V.Stop:
            note(ident, info["what"], (time.time() - info["began"]) / 3600 * info["usd_h"] + info["traffic_usd"])
            print("box deleted:", V.delete(ident))
            raise
        print("job started. The box now works on its own", flush=True)
    return finish(box, info, follow(a, box, info))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["pack", "offers", "smoke", "compare", "resume", "clean"])
    p.add_argument("--max-usd", type=float, default=0)
    p.add_argument("--machine", type=int, nargs="+", help="only these (offer numbers change all the time, machine numbers do not); gone = nothing is rented")
    p.add_argument("--key", type=Path, default=ROOT / "results/tools/vast_key.pub")
    p.add_argument("--poll", type=float, default=10)
    p.add_argument("--every", type=float, default=60, help="seconds between two copies home")
    a = p.parse_args()
    os.environ["PATH"] += f":{ROOT / 'results/tools/vast/bin'}"
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        if a.what == "pack":
            return pack()
        if a.what == "offers":
            print("credit: $%.2f" % float(V.vast("show", "user").get("credit") or 0), "| high ports reachable:", V.network_ok())
            print("best box now:", choose(V.vast("search", "offers", QUERY, "--storage", DISK, "-o", "dph"), 100, 4))
            return 0
        if a.what == "clean":
            print("deleted:", [(i, V.delete(i)) for i in V.ours(V.vast("show", "instances"))] or "nothing of ours was there")
            return 0
        return resume(a) if a.what == "resume" else rent(a)
    except V.Stop as e:
        print(f"STOP: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
