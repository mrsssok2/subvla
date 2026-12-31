import hashlib
import json
import re
from pathlib import Path

import pytest

from subvla_core import flags as F

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ON = {}     # flag -> user decision + held-out evidence


def test_every_flag_defaults_off_and_is_documented():
    text = F.FLAGS_PATH.read_text()
    for k, v in F.load_flags().items():
        assert re.fullmatch(r"[a-z][a-z0-9_]*", k)
        assert v == (k in DEFAULT_ON), f"{k}: default-on without a user decision"
        assert re.search(rf"^{k}: \w+\s+# .+", text, re.M), f"{k} has no comment"
    assert not any("safety" in k for k in F.load_flags()), "the safety layer must not have a switch"


def test_flag_env_and_unknown_names(tmp_path, monkeypatch):
    f = tmp_path / "flags.yaml"
    f.write_text("a: false\nb: false\n")
    assert not F.flag("a", f)
    monkeypatch.setenv("SUBVLA_FLAGS", "a")
    assert F.flag("a", f) and not F.flag("b", f)
    with pytest.raises(KeyError):
        F.flag("nope", f)
    f.write_text("a: 1\n")
    with pytest.raises(ValueError):
        F.load_flags(f)


def test_lock_script_is_the_shared_one():
    mine = (ROOT / "scripts/gpu_lock.sh").read_bytes()
    assert b"GPU_LOCK_VERSION=2" in mine
    others = [p for p in ROOT.parent.glob("*/scripts/gpu_lock.sh") if p.parents[1].name in ("skyfetch", "vendbot")]
    for p in others:
        assert p.read_bytes() == mine, p


def test_incident_log_format():
    need = {"id", "date", "component", "symptom", "root_cause", "evidence", "fix_commit", "test_added"}
    seen = set()
    for line in (ROOT / "docs/incidents/incidents.jsonl").read_text().splitlines():
        r = json.loads(line)
        assert set(r) == need and re.fullmatch(r"SV-INC-\d{4}-\d\d-\d\d-\d\d", r["id"]) and r["id"] not in seen
        assert isinstance(r["evidence"], list) and r["evidence"]
        seen.add(r["id"])


def test_exam_files_match_their_pins():
    """Hashes only: this test never looks inside a suite."""
    pins = ROOT / "heldout/PINS.sha256"
    listed = {}
    if pins.exists():
        for line in pins.read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            listed[Path(name.lstrip("*")).name] = digest
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "heldout").glob("*.yaml")}
    changed = [n for n in listed if files.get(n) != listed[n]]
    assert not changed, "pinned exam files are missing or changed"


def test_the_private_cases_are_not_in_git():
    """Names and hashes only. The new cases stay on the user's laptop until the exam is over."""
    import subprocess
    assert not subprocess.run(["git", "-C", str(ROOT), "ls-files", "--", "heldout_v2"], capture_output=True, text=True, check=True).stdout
    pins = ROOT / "docs/exam2/PINS.sha256"
    if pins.exists() and (ROOT / "heldout_v2").exists():
        listed = {Path(n.lstrip("*")).name: d for d, n in (x.split(maxsplit=1) for x in pins.read_text().splitlines() if x.strip())}
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "heldout_v2").glob("*.yaml")}
        assert files == listed, "private exam files are missing or changed"
