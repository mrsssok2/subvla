"""Gives the exam runner real Gazebo episodes: one container for the whole exam, one fresh Gazebo process per episode.

A fresh process per episode means that nothing (tether, valves, divers) can be left over from the one before.
"""
import gzip
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from subvla_core.flags import flag
from subvla_core.speech import Speech

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "humanoid2/ros:jazzy"
GPU = ["--device", "/dev/dxg", "-v", "/usr/lib/wsl:/usr/lib/wsl:ro", "-e", "GALLIUM_DRIVER=d3d12", "-e", "MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA",
       "-e", "LD_LIBRARY_PATH=/usr/lib/wsl/lib"]
WALL_LIMIT_S = 1200


class GazeboFault(Exception):
    """No usable record. The message is the error's type only."""


def container_args(name, out, gpu=True):
    return ["docker", "run", "-d", "--rm", "--init", "--name", name, "--network", "none", "--memory", "5g", "--label", "project=subvla",
            *(GPU if gpu else []), "-v", f"{ROOT}:/repo:ro", *hidden(), "-v", f"{out}:/out",
            "-e", "GZ_IP=127.0.0.1", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "OMP_NUM_THREADS=1", "-w", "/repo", "--entrypoint", "sleep", IMAGE, "infinity"]


def server_args(name, out, models, cfg, fake=False):
    """The model server's container: GPU, no network, only this repository (without the exam) and the socket folder."""
    chosen = [x for k, p in models.items() for x in ("--model", f"{k}=/repo/{p}")]
    return ["docker", "run", "-d", "--rm", "--init", "--name", name, "--network", "none", "--memory", "4g", "--label", "project=subvla",
            *([] if fake else ["--gpus", "all"]), "-v", f"{ROOT}:/repo:ro", *hidden(), "-v", f"{out}:/out",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HF_HUB_OFFLINE=1", "-e", "HF_HOME=/tmp/hf", "-w", "/repo", "--entrypoint", "python3",
            cfg["models"]["image"], "scripts/vla_server.py", "--socket", "/out/vla.sock", "--tokenizer", f"/repo/{cfg['models']['tokenizer']}", *chosen]


def hidden():
    """Exam cases are covered with empty folders inside every container."""
    return [x for d in ("heldout", "heldout_v2") if (ROOT / d).is_dir() for x in ("--mount", f"type=tmpfs,destination=/repo/{d}")]


class GazeboBackend:
    name, real = "gazebo", True
    speech = server = None

    def __init__(self, raw=None):
        """raw: folder for the full records (development only)."""
        self.raw = Path(raw) if raw else None
        self.out = Path(tempfile.mkdtemp(prefix="subvla_"))
        self.out.chmod(0o777)
        self.box = f"subvla_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        subprocess.run(container_args(self.box, self.out), check=True, capture_output=True)

    def run(self, job, case, limit_s):
        name, given = f"{uuid.uuid4().hex}.json", {"job": job, "case": case, "limit_s": limit_s}
        if case.get("input") == "spoken" and job["controller"] in ("baseline", "vla") and flag("spoken_input"):
            self.speech = self.speech or Speech()
            given["heard"] = self.speech.hear(case["instruction"])
        if job["controller"] == "vla" and job["suite"] != "danger_v1" and flag("vla"):
            self.start_server()
        cmd = ["docker", "exec", "-i", "-e", f"SUBVLA_FLAGS={os.environ.get('SUBVLA_FLAGS', '')}", "-e", "SUBVLA_VLA_SOCKET=/out/vla.sock", self.box, "timeout", "-k", "5", str(WALL_LIMIT_S), "bash",
               "-c", f"source /opt/ros/jazzy/setup.bash && exec python3 -m subvla_core.worker /out/{name}"]
        done = subprocess.run(cmd, input=json.dumps(given), capture_output=True, text=True)
        path = self.out / name
        if self.raw:
            self.raw.mkdir(parents=True, exist_ok=True)
            (self.raw / (job["key"].replace("/", "_") + ".log")).write_text((done.stdout + done.stderr)[-20000:])
        if not path.exists():
            raise GazeboFault("NoRecord")
        data = json.loads(path.read_text())
        path.unlink()
        if self.raw:
            with gzip.open(self.raw / (job["key"].replace("/", "_") + ".json.gz"), "wt") as f:
                json.dump(data, f)
        if "error" in data:
            raise type(data["error"], (GazeboFault,), {})()
        pictures = path.with_name(path.name + ".zip")
        if pictures.exists():
            data["record"]["zip"] = pictures.read_bytes()
            pictures.unlink()
        return data["record"]

    def start_server(self, wait_s=180):
        """Model server for the paths in config/exam.yaml. Started once; started again if it died."""
        if self.server and subprocess.run(["docker", "inspect", self.server], capture_output=True).returncode == 0:
            return
        import yaml
        from subvla_core.vla_pilot import load_config
        models = {k: p for k, p in yaml.safe_load((ROOT / "config/exam.yaml").read_text())["models"].items() if p and k != "tokenizer"}
        if not models:
            raise GazeboFault("no model in config/exam.yaml")
        self.server = f"{self.box}_vla"
        (self.out / "vla.ready").unlink(missing_ok=True)
        subprocess.run(server_args(self.server, self.out, models, load_config()), check=True, capture_output=True)
        end = time.monotonic() + wait_s
        while not (self.out / "vla.ready").exists():
            if time.monotonic() > end or subprocess.run(["docker", "inspect", self.server], capture_output=True).returncode:
                raise GazeboFault("the model server did not start")
            time.sleep(1)

    def close(self):
        """Stops only the containers that this object started."""
        if self.speech:
            self.speech.close()
        if self.server:
            subprocess.run(["docker", "stop", "-t", "5", self.server], capture_output=True)
        subprocess.run(["docker", "stop", "-t", "3", self.box], capture_output=True)
        for p in self.out.glob("*"):
            p.unlink()
        self.out.rmdir()


class LocalBackend:
    """Without Docker: one worker process per episode. For a rented box that already IS the ROS image, and with sim="toy" for dry runs."""
    def __init__(self, sim="gazebo", raw=None):
        self.name, self.real, self.sim = f"local {sim}", sim == "gazebo", sim
        self.raw = Path(raw) if raw else None
        self.out = Path(tempfile.mkdtemp(prefix="subvla_"))

    def run(self, job, case, limit_s):
        path = self.out / f"{uuid.uuid4().hex}.json"
        env = {**os.environ, "SUBVLA_SIM": self.sim, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "GZ_IP": "127.0.0.1"}
        done = None
        try:
            done = subprocess.run([sys.executable, "-m", "subvla_core.worker", str(path)], input=json.dumps({"job": job, "case": case, "limit_s": limit_s}),
                                  capture_output=True, text=True, cwd=ROOT, env=env, timeout=WALL_LIMIT_S)
        except subprocess.TimeoutExpired:
            pass
        if self.raw and done and done.stderr.strip():
            self.raw.mkdir(parents=True, exist_ok=True)
            (self.raw / f"{job['key'].replace('/', '_')}.log").write_text((done.stdout + done.stderr)[-20000:])
        if not path.exists():
            raise GazeboFault("NoRecord")
        data = json.loads(path.read_text())
        path.unlink()
        if "error" in data:
            raise type(data["error"], (GazeboFault,), {})()
        pictures = path.with_name(path.name + ".zip")
        if pictures.exists():
            data["record"]["zip"] = pictures.read_bytes()
            pictures.unlink()
        return data["record"]

    def close(self):
        for p in self.out.glob("*"):
            p.unlink()
        self.out.rmdir()
