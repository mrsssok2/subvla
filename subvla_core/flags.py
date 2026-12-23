"""Feature flags from config/flags.yaml. Undeclared names raise.

For one run, turn flags on with the env var SUBVLA_FLAGS=name1,name2. The file itself is never edited for a run.
"""
import os
from pathlib import Path

import yaml

FLAGS_PATH = Path(__file__).resolve().parents[1] / "config" / "flags.yaml"


def load_flags(path=None):
    data = yaml.safe_load(Path(path or FLAGS_PATH).read_text()) or {}
    for k, v in data.items():
        if not isinstance(v, bool):
            raise ValueError(f"flag {k!r} must be true/false, got {v!r}")
    return data


def flag(name, path=None):
    flags = load_flags(path)
    env = {f.strip() for f in os.environ.get("SUBVLA_FLAGS", "").split(",") if f.strip()}
    for f in env | {name}:
        if f not in flags:
            raise KeyError(f"unknown flag {f!r}: declare it in config/flags.yaml (default false)")
    return flags[name] or name in env
