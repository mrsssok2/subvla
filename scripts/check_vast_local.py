#!/usr/bin/env python3
"""Rehearsal of the paid speed test on this laptop: a real container plays the rented box, the real program runs unchanged. No internet box, no rupees.

  .venv/bin/python scripts/check_vast_local.py          about 1 to 6 min (the container installs the login service like the real box)
  .venv/bin/python scripts/check_vast_local.py --install     also with a made-up GPU display: compiler, LeRobot from PyPI, converting the demos, up to the training probe. The box is then
                                                                 gurdy3/vla:cuda without its LeRobot: PyTorch 2.7.1 like the image on Vast, no compiler, no login service
  .venv/bin/python scripts/check_vast_local.py --train       the full training run (vast_train.py) with a stand-in for the training: speed, decision, two models, small checkpoints
                                                             home, a cut connection, a box that dies in the second model, going on with --resume on a new box. About 6 min
It proves: start command, login service, key, network check, upload with sha256, start of vla_box.py, fetching the results, deleting. It ends at "needs a GPU": there is none
in the container, and that is the expected end (with --install: "PyTorch finds no GPU", after the converting; nothing is trained here). NOT proven: Vast's own system and everything on the GPU.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "gurdy2/vision:cuda"        # here already, built on the PyTorch runtime image, also without a login service
VASTAI = '''#!{py}
import json, os, subprocess, sys
d = os.environ["FAKE_DIR"]; a = [x for x in sys.argv[1:] if x != "--raw"]
sh = lambda *c: subprocess.run(["docker", *c], capture_output=True, text=True)
name = "subvla_pretend_box"
if a[:2] == ["search", "offers"]:
    print(json.dumps([{{"id": 1, "dph_total": 0.39, "gpu_name": "pretend", "geolocation": "Laptop, IN"}}]))
elif a[:2] == ["create", "instance"]:
    r = sh("run", "-d", "--init", "--user", "0", "--memory", "3g", "--cpus", "3", "--label", "project=subvla", "--name", name, *(["-v", d + "/bashrc:/root/.bashrc:ro"] if os.path.exists(d + "/bashrc") else []), "-p", "127.0.0.1::22", "-e", "CONTAINER_ID=1", "-e", "CONTAINER_API_KEY=none", *(["-v", d + "/nvidia-smi:/usr/bin/nvidia-smi:ro"] if os.path.exists(d + "/nvidia-smi") else []),
           "--entrypoint", a[a.index("--entrypoint") + 1], "{image}", *a[a.index("--args") + 1:])
    if os.path.exists(d + "/uninstall"):
        print(sh("exec", name, "bash", "-c", ". /root/.bashrc; python3 -m pip uninstall -y lerobot evdev").stdout[-200:], file=sys.stderr)
    print(json.dumps({{"success": r.returncode == 0, "new_contract": 1}}) if r.returncode == 0 else r.stderr)
elif a[:2] in (["show", "instances"], ["show", "instance"]):
    if os.path.exists(d + "/hang"):             # no internet: Vast does not answer either
        os.remove(d + "/hang"); __import__("time").sleep(200)
    r = sh("inspect", name)
    rows = [{{"id": 1, "label": "subvla-speed-test", "actual_status": x["State"]["Status"], "public_ipaddr": "127.0.0.1", "ports": x["NetworkSettings"]["Ports"]}} for x in json.loads(r.stdout or "[]")]
    print(json.dumps(rows if a[1] == "instances" else (rows or [{{}}])[0]))
elif a[0] == "logs":
    r = sh("logs", name); print(r.stdout + r.stderr)
elif a[:2] == ["destroy", "instance"]:
    sh("rm", "-f", name)
'''


CUT = "pkill -STOP -o -x sshd; for p in $(pgrep -x sshd | tail -n +2); do kill $p; done; sleep SECONDS; pkill -CONT -o -x sshd"


def gpu_box(t):
    """A made-up GPU display, and the paths of the image's packages for the login."""
    (t / "nvidia-smi").write_text("#!/bin/sh\necho 'pretend RTX 4090, 24564'\n")
    (t / "nvidia-smi").chmod(0o755)
    home = "/home/ubuntu/.local"
    (t / "bashrc").write_text(f"export PYTHONUSERBASE={home}\nexport LD_LIBRARY_PATH=$(ls -d {home}/lib/python3.11/site-packages/nvidia/*/lib | tr '\\n' ':')\n")


def rehearse_training(t, env):
    sys.path.insert(0, str(ROOT))
    from scripts import vast_train as T
    gpu_box(t)
    for kind, mb in (("mini", 1), ("full", 40)):
        (t / "data" / kind).mkdir(parents=True)
        (t / "data" / kind / "x.bin").write_bytes(os.urandom(mb * 1_000_000))
    T.pack(t / "data", t / "up")
    cmd = [sys.executable, str(ROOT / "scripts/vast_train.py"), "run", "--pretend", "--upload", str(t / "up"), "--out", str(t / "out"), "--spent", str(t), "--key", str(t / "key.pub"),
           "--poll", "2", "--quiet-s", "50", "--save-s", "11", "--box-args=--rehearsal"]
    inside = lambda c: subprocess.run(["docker", "exec", "subvla_pretend_box", "bash", "-c", c], capture_output=True, text=True)
    good = []
    for part in ("first box", "second box"):
        with open(t / "log.txt", "w") as f:
            p = subprocess.Popen(cmd + (["--resume"] if part == "second box" else []), env=env, stdout=f, stderr=subprocess.STDOUT)
            cut = hung = False
            while p.poll() is None:
                time.sleep(2)
                state = inside("cat /workspace/subvla/runs/state.json").stdout
                if part == "first box" and not cut and '"step": 3' in state:
                    cut = bool(inside(CUT.replace("SECONDS", "100")))           # the VPN is down for twice the 15-minute rule (here 50 s), Vast answers
                if part == "first box" and cut and not hung and '"model": "camera_only"' in state and '"step": 2' in state:
                    (t / "hang").touch()        # now Vast does not answer either
                    hung = bool(inside(CUT.replace("SECONDS", "20")))
                if part == "first box" and '"model": "camera_only"' in state and '"step": 5' in state:
                    subprocess.run(["docker", "rm", "-f", "subvla_pretend_box"], capture_output=True)
        info = json.loads((t / "out/summary.json").read_text())
        print(f"--- {part}:", (t / "log.txt").read_text()[-3500:])
        text = (t / "log.txt").read_text()
        good += [info["deleted"], cut, hung, "Vast sees the box: training" in text, "connected again" in text, info.get("lost_connections", 0) > 0 and "gone" in info["result"] and info["checkpoints_here"]["camera_only"] > 0] if part == "first box" else \
                [info["deleted"], info["result"] == "OK", info["resumed_from"][0] == info["steps"], 0 < info["resumed_from"][1] < info["steps"], set(info["checkpoints_here"].values()) == {info["steps"]}]
    # the weights at home are the trained ones, and the frozen ones come back from the base model
    test = ("import sys, json; sys.path.insert(0, '/repo'); from pathlib import Path; from safetensors.torch import load_file, save_file; import torch; from scripts.vla_run import unpack_light\n"
            "base = {f'frozen.{i}': torch.full((500, 500), float(i), dtype=torch.bfloat16) for i in range(4)} | {'expert.w': torch.zeros(300, 300, dtype=torch.bfloat16)}\n"
            "save_file(base, '/tmp/base.safetensors')\n"
            "for f in sorted(Path('/light').glob('*.tar')):\n"
            "    unpack_light(f, '/tmp/base.safetensors', Path('/tmp') / f.stem); w = load_file(f'/tmp/{f.stem}/pretrained_model/model.safetensors'); n = int(f.stem.rsplit('_', 1)[1])\n"
            "    assert set(w) == set(base) and (w['expert.w'] == torch.tensor(float(n), dtype=torch.bfloat16)).all() and all(torch.equal(w[k], base[k]) for k in base if 'frozen' in k)\n"
            "    print(f.name, f.stat().st_size, 'is whole again')\n")
    r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--memory", "2g", "--label", "project=subvla", "--entrypoint", "python3", "-v", f"{ROOT}/scripts:/repo/scripts:ro",
                        "-v", f"{ROOT}/subvla_core:/repo/subvla_core:ro", "-v", f"{ROOT}/config:/repo/config:ro", "-v", f"{t}/out/light:/light:ro", "gurdy3/vla:cuda", "-c", test], capture_output=True, text=True)
    good += [r.returncode == 0 and r.stdout.count("whole") >= 2]
    print("--- checkpoints at home:", r.stdout, r.stderr[-800:], "\nparts:", good)
    print("REHEARSAL OK" if all(good) else "REHEARSAL FAILED")
    return int(not all(good))


def main():
    if subprocess.run(["docker", "inspect", "subvla_pretend_box"], capture_output=True).returncode == 0:
        sys.exit("a container subvla_pretend_box exists already: look at it first")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "vastai").write_text(VASTAI.format(py=sys.executable, image="gurdy3/vla:cuda" if {"--install", "--train"} & set(sys.argv) else IMAGE))
        (t / "vastai").chmod(0o755)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(t / "key")], check=True)
        if "--train" in sys.argv:
            return rehearse_training(t, os.environ | {"PATH": f"{t}:{os.environ['PATH']}", "FAKE_DIR": str(t)})
        install, rest = "--install" in sys.argv, [x for x in sys.argv[1:] if x != "--install"]
        if install:
            gpu_box(t)
            (t / "uninstall").touch()
        tar = Path(rest[0]) if rest else ROOT / "results/upload_speed_test/subvla_upload.tar"
        sha = subprocess.run(["sha256sum", str(tar)], capture_output=True, text=True, check=True).stdout.split()[0]
        env = os.environ | {"PATH": f"{t}:{os.environ['PATH']}", "FAKE_DIR": str(t)}
        if install:                             # one minute after the start of the job all connections break, for 40 s nobody can log in
            cut = ("for i in $(seq 300); do docker exec subvla_pretend_box test -f /workspace/job.sh 2>/dev/null && break; sleep 1; done; sleep 60; "
                   "docker exec subvla_pretend_box bash -c 'pkill -STOP -o -x sshd; for p in $(pgrep -x sshd | tail -n +2); do kill $p; done; sleep 40; pkill -CONT -o -x sshd'")
            subprocess.Popen(["bash", "-c", cut], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        r = subprocess.run([sys.executable, str(ROOT / "scripts/vast_speed_test.py"), "run", "--max-inr", "27", "--tar", str(tar), "--sha256", sha, "--key", str(t / "key.pub"), "--out", str(t / "out"), "--poll", "3"],
                           env=env, capture_output=True, text=True)
        info = json.loads((t / "out/speed_test.json").read_text())
        inside = json.loads((t / "out/box_1/summary.json").read_text()) if (t / "out/box_1/summary.json").exists() else {}
        logs = {f.name: f.read_text() for f in sorted((t / "out/box_1").glob("*.log"))}
        log = (t / "out/box_1.log").read_text() if (t / "out/box_1.log").exists() else ""
    gone = subprocess.run(["docker", "inspect", "subvla_pretend_box"], capture_output=True).returncode != 0
    print(json.dumps(info, indent=1), "\n--- vla_box.py in the box:", inside.get("result"), "\n--- the box printed:\n" + log[-2500:], "\n--- stderr:", r.stderr[-800:])
    for name, text in logs.items():
        print(f"--- {name}:", text[-300:])
    end = "PyTorch finds no GPU" if install else "needs a GPU"
    ok = "SUBVLA SUMMARY" in log and (not install or info.get("lost_connections", 0) > 0) and "start_minutes" in info and "upload_minutes" in info and end in str(inside.get("result")) and info["deleted"] and gone
    print("REHEARSAL OK" if ok else "REHEARSAL FAILED")
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
