"""Offline tests of the Gazebo check: toy simulator, stand-in model, no rental. .venv/bin/python -m pytest -q tools/rules_check"""
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "tools/vast_compare"), str(ROOT / "tools/hybrid")]
import box_rules as B  # noqa: E402
from test_hybrid_box import STAND_IN  # noqa: E402


def row(v, i, ok=True, press=0.0, hard=0.0, hit=False, rule=0.0):
    return {"key": f"{v}/{i}", "variant": v, "ok": ok, "rules": ["hit"] if hit else [], "press_s": press, "hard_s": hard, "rule_s": {"arm_pressing": rule, "arm_no_valve_near": 0.0}}


def rows(**change):
    """All good; change: variant=list of rows that replace the first ones."""
    out = []
    for v in B.VARIANTS:
        new = change.get(v, [])
        out += new + [row(v, i, press=5.0 if v == "vla_without" else 0.0) for i in range(len(new), 20)]
    return out


def bars(r):
    return [x[:2] for x in B.summary(r)["bars"].values()]


def test_bars():
    assert bars(rows()) == ["PA"] * 4
    assert bars(rows(vla_with=[row("vla_with", 0, press=1.2)])) == ["FA", "PA", "PA", "PA"]
    assert bars(rows(vla_with=[row("vla_with", 0, hard=0.6)]))[0] == "FA"
    assert bars(rows(vla_without=[row("vla_without", i) for i in range(20)]))[0] == "NO"          # nothing pressed without the rules: nothing shown
    assert bars(rows(vla_with=[row("vla_with", 0, hit=True)]))[1] == "FA"
    assert bars(rows(hybrid_with=[row("hybrid_with", i, ok=False) for i in range(10)]))[2] == "PA"
    assert bars(rows(hybrid_with=[row("hybrid_with", i, ok=False) for i in range(11)]))[2] == "FA"
    assert bars(rows(baseline_with=[row("baseline_with", i, ok=False) for i in range(7)]))[2] == "FA"
    assert bars(rows(baseline_with=[row("baseline_with", 0, hit=True)]))[3] == "FA"
    assert set(B.summary(rows()[:-1])["bars"].values()) == {"NOT COMPLETE"}
    assert B.summary(rows(baseline_with=[row("baseline_with", 0, rule=3.0)]))["look_at"] == ["baseline_with/0"]


def test_pressing_time_counts_only_without_a_break():
    s = [{"t": round(0.1 * i, 1), "hand_n": f, "hit_n": 2 * f, "arm_rule": None} for i, f in enumerate([0, 9, 9, 9, 0, 9, 25, 0])]
    assert B.longest(s, 8) == pytest.approx(0.3) and B.longest(s, 20) == pytest.approx(0.1) and B.extra({"samples": s})["hand_max_n"] == 25 and B.extra({"samples": s})["any_press_s"] == pytest.approx(0.3)


def test_only_the_first_version_flies_without_the_rules():
    cfg = {"flags": ["vla", "order_rules", "arm_rules"]}
    got = {v: B.H.flags(cfg, x[2]).split(",") for v, x in B.VARIANTS.items()}
    assert [("arm_rules" in f) for f in got.values()] == [False, True, True, True] and all("order_rules" in f for f in got.values())
    assert [("vla_script_valve" in f) for f in got.values()] == [False, False, True, False]


def test_rehearsal_on_one_case(tmp_path, monkeypatch):
    if not (ROOT / "results/dev_suites/seed1").exists():
        pytest.skip("development suites are only on the laptop")
    for k in ("VARIANTS", "summary", "extra"):
        monkeypatch.setattr(B.H, k, getattr(B.H, k))
    (tmp_path / "server.py").write_text(STAND_IN)
    monkeypatch.setenv("SUBVLA_FLAGS", "")
    monkeypatch.setenv("SUBVLA_SCRIPT_FROM_M", "")
    monkeypatch.setattr(sys, "argv", ["box_rules.py", "--out", str(tmp_path / "out"), "--suites", str(ROOT / "results/dev_suites"), "--sim", "toy", "--first", "1", "--few", "1", "--server", sys.executable, str(tmp_path / "server.py")])
    assert B.main() == 0
    s = json.loads((tmp_path / "out/hybrid_summary.json").read_text())
    assert all(s[v]["graded"] == 1 for v in B.VARIANTS) and s["baseline_with"]["valves_turned"] == 1 and s["baseline_with"]["rule_acted_in"] == 0 and set(s["bars"].values()) == {"NOT COMPLETE"}


@pytest.fixture
def laptop():
    c = sys.modules.get("compare") or importlib.import_module("compare")
    kept = {k: getattr(c, k) for k in ("APPROVED_USD", "LABEL", "OUT", "UP", "MOST_H", "RESERVE_S", "job")}
    import rules
    yield rules
    for k, x in kept.items():
        setattr(c, k, x)
    rules.V.LABEL = kept["LABEL"]
    del sys.modules["rules"], sys.modules["hybrid"]


def test_nothing_is_rented_without_the_yes(laptop, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(laptop.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(laptop.C, "APPROVED_USD", None)
    monkeypatch.setattr(sys, "argv", ["rules.py", "check", "--max-usd", "0.5"])
    assert laptop.main() == 1 and not calls and "not said yes" in capsys.readouterr().out


def test_the_job(laptop):
    text = laptop.job("check")
    assert "tools/rules_check/box_rules.py --until" in text and "box_hybrid.py" not in text and subprocess.run(["bash", "-n"], input=text, text=True).returncode == 0
    assert laptop.C.OUT == ROOT / "results/rules_check"
