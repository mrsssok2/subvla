#!/usr/bin/env python3
"""Rehearsal of the paid speed test on this laptop: a real container plays the rented box, the real program runs unchanged. No internet box, no rupees.

  .venv/bin/python scripts/check_vast_local.py          about 1 to 6 min (the container installs the login service like the real box)
  .venv/bin/python scripts/check_vast_local.py --install     also with a made-up GPU display: compiler, LeRobot from PyPI, converting the demos, up to the training probe. The box is then
                                                                 gurdy3/vla:cuda without its LeRobot: PyTorch 2.7.1 like the image on Vast, no compiler, no login service
It proves: start command, login service, key, network check, upload with sha256, start of vla_box.py, fetching the results, deleting. It ends at "needs a GPU": there is none
in the container, and that is the expected end (with --install: "PyTorch finds no GPU", after the converting; nothing is trained here). NOT proven: Vast's own system and everything on the GPU.
"""
import json
import os
import subprocess
import sys
import tempfile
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
    if os.path.exists(d + "/bashrc"):
        print(sh("exec", name, "bash", "-c", ". /root/.bashrc; python3 -m pip uninstall -y lerobot evdev").stdout[-200:], file=sys.stderr)
    print(json.dumps({{"success": r.returncode == 0, "new_contract": 1}}) if r.returncode == 0 else r.stderr)
elif a[:2] in (["show", "instances"], ["show", "instance"]):
    r = sh("inspect", name)
    rows = [{{"id": 1, "label": "subvla-speed-test", "actual_status": x["State"]["Status"], "public_ipaddr": "127.0.0.1", "ports": x["NetworkSettings"]["Ports"]}} for x in json.loads(r.stdout or "[]")]
    print(json.dumps(rows if a[1] == "instances" else (rows or [{{}}])[0]))
elif a[0] == "logs":
    r = sh("logs", name); print(r.stdout + r.stderr)
elif a[:2] == ["destroy", "instance"]:
    sh("rm", "-f", name)
'''


def main():
    if subprocess.run(["docker", "inspect", "subvla_pretend_box"], capture_output=True).returncode == 0:
        sys.exit("a container subvla_pretend_box exists already: look at it first")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "vastai").write_text(VASTAI.format(py=sys.executable, image="gurdy3/vla:cuda" if "--install" in sys.argv else IMAGE))
        (t / "vastai").chmod(0o755)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(t / "key")], check=True)
        install, rest = "--install" in sys.argv, [x for x in sys.argv[1:] if x != "--install"]
        if install:
            (t / "nvidia-smi").write_text("#!/bin/sh\necho 'pretend RTX 4090, 24564'\n")
            (t / "nvidia-smi").chmod(0o755)
            home = "/home/ubuntu/.local"        # there this image keeps its packages; the login gets the paths from here
            (t / "bashrc").write_text(f"export PYTHONUSERBASE={home}\nexport LD_LIBRARY_PATH=$(ls -d {home}/lib/python3.11/site-packages/nvidia/*/lib | tr '\\n' ':')\n")
        tar = Path(rest[0]) if rest else ROOT / "results/upload_speed_test/subvla_upload.tar"
        sha = subprocess.run(["sha256sum", str(tar)], capture_output=True, text=True, check=True).stdout.split()[0]
        env = os.environ | {"PATH": f"{t}:{os.environ['PATH']}", "FAKE_DIR": str(t)}
        r = subprocess.run([sys.executable, str(ROOT / "scripts/vast_speed_test.py"), "run", "--max-inr", "27", "--tar", str(tar), "--sha256", sha, "--key", str(t / "key.pub"), "--out", str(t / "out"), "--poll", "3"],
                           env=env, capture_output=True, text=True)
        info = json.loads((t / "out/speed_test.json").read_text())
        inside = json.loads((t / "out/summary.json").read_text()) if (t / "out/summary.json").exists() else {}
        logs = {f.name: f.read_text() for f in sorted((t / "out").glob("*.log")) if f.name != "box_1.log"}
        log = (t / "out/box_1.log").read_text() if (t / "out/box_1.log").exists() else ""
    gone = subprocess.run(["docker", "inspect", "subvla_pretend_box"], capture_output=True).returncode != 0
    print(json.dumps(info, indent=1), "\n--- vla_box.py in the box:", inside.get("result"), "\n--- the box printed:\n" + log[-700:], "\n--- stderr:", r.stderr[-800:])
    for name, text in logs.items():
        print(f"--- {name}:", text[-1200:])
    end = "PyTorch finds no GPU" if install else "needs a GPU"
    ok = "start_minutes" in info and "upload_minutes" in info and end in str(inside.get("result")) and info["deleted"] and gone
    print("REHEARSAL OK" if ok else "REHEARSAL FAILED")
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
