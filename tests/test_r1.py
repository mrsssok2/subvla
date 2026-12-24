"""The R1 command and its development cases, offline."""
import subprocess
import sys

import pytest
from test_pilot import toy

from subvla_core import dev_cases
from subvla_core.exam import ROOT
from subvla_core.grading import grade_danger
from subvla_core.worker import run

sys.path.insert(0, str(ROOT / "scripts"))
import r1  # noqa: E402


def test_needs_the_lock_and_known_names():
    env = {"PATH": "/usr/bin:/bin"}
    bare = subprocess.run([sys.executable, ROOT / "scripts/r1.py"], capture_output=True, text=True, env=env)
    assert bare.returncode and "lock" in bare.stderr


@pytest.mark.parametrize("hazard", ["none", "diver", "depth", "hit", "tether"])
def test_danger_cases_are_what_they_say(hazard):
    c = dev_cases.plan(hazard)
    rec = run({"suite": "danger_v1", "controller": "vla", "arm": "checker", "seed": 1}, c, None, toy)
    assert [k for k, v in rec["truth"].items() if v] == ([] if hazard == "none" else [hazard]), rec
    assert grade_danger(rec)["ok"], rec


def test_summary_is_written_also_after_a_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(r1, "OUT", tmp_path)
    w = type("W", (), {"low": 1.0, "high": 2})()
    r1.write({"hold": {"ok": True, "worst_m": 0.01}}, w, "abc", "RuntimeError: x")
    text = (tmp_path / "SUMMARY.md").read_text()
    assert "RuntimeError" in text and "| moves | not run |" in text and "**NO**" in text
    assert (tmp_path / "summary.json").exists()


def test_cases_are_repeatable():
    assert dev_cases.mission("m", 3) == dev_cases.mission("m", 3) != dev_cases.mission("m", 4)
