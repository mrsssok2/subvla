"""Spoken orders: the exam program reads the text aloud (Piper), the robot understands only the audio (Whisper).

Both run in an existing container without network (scripts/speech_worker.py), on the CPU. Models are read-only files outside this project;
their hashes are in config/speech.yaml. Texts and transcripts are never printed or written to disk: an exam text could be among them.
"""
import hashlib
import json
import os
import subprocess
import uuid
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/speech.yaml"


class SpeechFault(Exception):
    """The speech tools failed (not: the robot misunderstood)."""


def check_files(cfg):
    for name, f in cfg["files"].items():
        p, h = Path(f["path"]).expanduser(), hashlib.sha256()
        if not p.is_file():
            raise SpeechFault(f"{name} is missing")
        with open(p, "rb") as g:
            while part := g.read(1 << 22):
                h.update(part)
        if h.hexdigest() != f["sha256"]:
            raise SpeechFault(f"{name} is not the expected file")


def container_args(name, cfg):
    mounts = [x for host, inside in cfg["mounts"].items() for x in ("-v", f"{Path(host).expanduser()}:{inside}:ro")]
    return ["docker", "run", "-i", "--rm", "--init", "--name", name, "--network", "none", "--memory", cfg["memory"], "--label", "project=subvla",
            *mounts, "-v", f"{ROOT / 'scripts/speech_worker.py'}:/speech_worker.py:ro", "-e", "PYTHONPATH=/piper", "-e", f"OMP_NUM_THREADS={cfg['threads']}",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "python3", cfg["image"], "/speech_worker.py"]


class Speech:
    """hear(text) -> {text, audio_s, stt_s}. Starts at the first use. Every sentence is read and understood once per run of the program."""
    def __init__(self, cfg=None, start=None):
        self.cfg = cfg or yaml.safe_load(CONFIG.read_text())
        self.known, self.proc = {}, None
        self.start = start or self._start
        self.name = f"subvla_speech_{os.getpid()}_{uuid.uuid4().hex[:6]}"

    def _start(self):
        check_files(self.cfg)
        return subprocess.Popen(container_args(self.name, self.cfg), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    def hear(self, text):
        if text not in self.known:
            if self.proc is None or self.proc.poll() is not None:
                self.proc = self.start()
            try:
                self.proc.stdin.write(json.dumps({"text": text, "prompt": self.cfg["prompt"]}) + "\n")
                self.proc.stdin.flush()
                out = json.loads(self.proc.stdout.readline())
            except (OSError, ValueError):
                raise SpeechFault("no answer") from None
            if "error" in out:
                raise SpeechFault(out["error"])
            self.known[text] = {"text": str(out["text"]), "audio_s": float(out["audio_s"]), "stt_s": min(float(out["stt_s"]), self.cfg["stt_max_s"])}
        return dict(self.known[text])

    def close(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.stdin.close()                             # the worker ends at the end of its input, and --rm removes the container
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "stop", "-t", "3", self.name], capture_output=True)
        self.proc = None
