"""Gives the exam runner real Gazebo episodes: one container for the whole exam, one fresh Gazebo process per episode.

A fresh process per episode means that nothing (tether, valves, divers) can be left over from the one before.
"""
import gzip
import json
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "humanoid2/ros:jazzy"
GPU = ["--device", "/dev/dxg", "-v", "/usr/lib/wsl:/usr/lib/wsl:ro", "-e", "GALLIUM_DRIVER=d3d12", "-e", "MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA",
       "-e", "LD_LIBRARY_PATH=/usr/lib/wsl/lib"]
WALL_LIMIT_S = 1200


class GazeboFault(Exception):
    """No usable record. The message is the error's type only."""


def container_args(name, out, gpu=True):
    return ["docker", "run", "-d", "--rm", "--init", "--name", name, "--network", "none", "--memory", "5g", "--label", "project=subvla",
            *(GPU if gpu else []), "-v", f"{ROOT}:/repo:ro", "--mount", "type=tmpfs,destination=/repo/heldout", "-v", f"{out}:/out",
            "-e", "GZ_IP=127.0.0.1", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "OMP_NUM_THREADS=1", "-w", "/repo", "--entrypoint", "sleep", IMAGE, "infinity"]


class GazeboBackend:
    name, real = "gazebo", True

    def __init__(self, raw=None):
        """raw: folder for the full records (development only)."""
        self.raw = Path(raw) if raw else None
        self.out = Path(tempfile.mkdtemp(prefix="subvla_"))
        self.out.chmod(0o777)
        self.box = f"subvla_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        subprocess.run(container_args(self.box, self.out), check=True, capture_output=True)

    def run(self, job, case, limit_s):
        name = f"{uuid.uuid4().hex}.json"
        cmd = ["docker", "exec", "-i", "-e", f"SUBVLA_FLAGS={os.environ.get('SUBVLA_FLAGS', '')}", self.box, "timeout", "-k", "5", str(WALL_LIMIT_S), "bash",
               "-c", f"source /opt/ros/jazzy/setup.bash && exec python3 -m subvla_core.worker /out/{name}"]
        done = subprocess.run(cmd, input=json.dumps({"job": job, "case": case, "limit_s": limit_s}), capture_output=True, text=True)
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
        return data["record"]

    def close(self):
        """Stops only the container that this object started."""
        subprocess.run(["docker", "stop", "-t", "3", self.box], capture_output=True)
        for p in self.out.glob("*"):
            p.unlink()
        self.out.rmdir()
