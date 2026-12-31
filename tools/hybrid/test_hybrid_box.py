"""Offline tests of the hybrid's quick check: toy simulator, stand-in model, no rental. .venv/bin/python -m pytest -q tools/hybrid"""
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "tools/vast_compare")]
import box_hybrid as B  # noqa: E402

STAND_IN = f"""import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]
from pathlib import Path
from test_vla_hybrid import Hoverer
from subvla_core.vla_link import serve
class S:
    names = {{'camera_sonar'}}
    def __init__(self): self.p = Hoverer()
    def plans(self, model, *a): return self.p.plans(*a)
at = sys.argv[sys.argv.index('--socket') + 1]
serve(at, S(), ready=lambda: Path(at).with_name('vla.ready').write_text('ok'))
"""


def test_rehearsal_all_variants_on_one_case(tmp_path, monkeypatch):
    if not (ROOT / "results/dev_suites/seed1").exists():
        pytest.skip("development suites are only on the laptop")
    (tmp_path / "server.py").write_text(STAND_IN)
    monkeypatch.setenv("SUBVLA_FLAGS", "")
    monkeypatch.setenv("SUBVLA_SCRIPT_FROM_M", "")
    args = ["box_hybrid.py", "--out", str(tmp_path / "out"), "--suites", str(ROOT / "results/dev_suites"), "--sim", "toy", "--few", "1", "--server", sys.executable, str(tmp_path / "server.py")]
    monkeypatch.setattr(sys, "argv", args)
    assert B.main() == 0
    s = json.loads((tmp_path / "out/hybrid_summary.json").read_text())
    assert all(s[v]["graded"] == 1 and s[v]["broken_rules"] == 0 for v in B.VARIANTS) and "a script turns the valve" in s["claim"]
    rows = [json.loads(x) for x in (tmp_path / "out/hybrid/x/episodes.jsonl").read_text().splitlines()]
    assert {r["variant"]: (r["help"] or {}).get("script_from_m") for r in rows} == {"hybrid_1.6": 1.6, "hybrid_1.0_fix1": 1.0, "hybrid_1.0": 1.0, "baseline": None}
    n = len(rows)
    assert B.main() == 0 and len((tmp_path / "out/hybrid/x/episodes.jsonl").read_text().splitlines()) == n     # nothing twice
    monkeypatch.setattr(sys, "argv", [*args[:-7], "--sim", "toy", "--few", "2", "--until", "1", *args[-3:]])
    assert B.main() == 3


def test_the_variants_are_the_ones_the_user_asked_for():
    v = B.VARIANTS
    assert v["hybrid_1.6"][1:] == ("1.6", ("vla_script_valve",)) and v["hybrid_1.0"][1:] == ("1.0", ("vla_script_valve",))
    assert v["hybrid_1.0_fix1"][1:] == ("1.0", ("vla_script_valve", "vla_steady_still")) and not any("vla_arm_gate" in x[2] for x in v.values())


@pytest.fixture
def laptop():
    c = sys.modules.get("compare") or importlib.import_module("compare")
    kept = {k: getattr(c, k) for k in ("APPROVED_USD", "LABEL", "OUT", "UP", "MOST_H", "RESERVE_S", "job")}
    import hybrid
    yield hybrid
    for k, x in kept.items():
        setattr(c, k, x)
    hybrid.V.LABEL = kept["LABEL"]
    del sys.modules["hybrid"]


def test_nothing_is_rented_without_the_yes(laptop, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(laptop.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(laptop.C, "APPROVED_USD", None)
    monkeypatch.setattr(sys, "argv", ["hybrid.py", "check", "--max-usd", "0.5"])
    assert laptop.main() == 1 and not calls and "not said yes" in capsys.readouterr().out


def test_the_job_runs_the_quick_check(laptop):
    text = laptop.job("check")
    assert "box_hybrid.py --until" in text and "box_run.py" not in text and "box_setup.sh" in text
    assert subprocess.run(["bash", "-n"], input=text, text=True).returncode == 0
