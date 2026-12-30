"""Offline tests of the retraining: toy simulator, stand-in model, no rental, no training. .venv/bin/python -m pytest -q tools/retrain"""
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "tools/vast_compare")]
import box_retrain as B  # noqa: E402

STAND_IN = f"""import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]
from pathlib import Path
from fake_vla import Follower
from subvla_core.vla_link import serve
class S:
    names = {{'camera_sonar'}}
    def __init__(self): self.p = Follower()
    def plans(self, model, *a): return self.p.plans(*a)
at = sys.argv[sys.argv.index('--socket') + 1]
serve(at, S(), ready=lambda: Path(at).with_name('vla.ready').write_text('ok'))
"""


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Everything but converting, merging and training."""
    (tmp_path / "server.py").write_text(STAND_IN)
    monkeypatch.setattr(sys, "argv", ["box_retrain.py", "--out", str(tmp_path / "out"), "--work", str(tmp_path / "work"), "--suites", str(ROOT / "results/dev_suites"), "--sim", "toy", "--few", "1",
                                      "--workers", "2", "--vla-workers", "2", "--server", sys.executable, str(tmp_path / "server.py")])
    trained = []
    monkeypatch.setattr(B.Retrain, "dataset", lambda self: tmp_path)
    monkeypatch.setattr(B.Retrain, "train", lambda self, model, data: trained.append(model) or tmp_path)
    return tmp_path, trained


def test_recording_and_pictures_then_a_failed_check_trains_nothing_more(run, monkeypatch, capsys):
    tmp, trained = run
    flown = []

    def fly(self, job, case, limit_s):
        if job["key"].startswith("check/"):
            flown.append((job["key"], B.os.environ["SUBVLA_FLAGS"]))
            limit_s = 0.6
        return real(self, job, case, limit_s)
    real = B.BoxBackend.run
    monkeypatch.setattr(B.BoxBackend, "run", fly)
    assert B.main() == 0 and trained == ["camera_sonar"]
    demos = sorted(p.name.rsplit("_", 1)[0] for p in (tmp / "work/corrections/demos").iterdir() if (p / "pictures.zip").exists())
    assert set(demos) == {"arm_close_valve", "near_close_valve", "vla_close_valve", "vla_find_leak"}
    v = json.loads((tmp / "out/verdict.json").read_text())
    assert not v["passed"] and v["valves"] == 20 and v["valves_graded"] == 20 and v["leaks_graded"] == 20
    assert all("close" not in f and "steady" not in f and "gate" not in f and "danger_checker" in f for _, f in flown) and [k.split("/")[1] for k, _ in flown[:20]] == ["valve"] * 20


def test_the_written_bar():
    row = lambda kind, ok, rules=(): {"kind": kind, "ok": ok, "rules": list(rules)}
    assert B.verdict([row("valve", True)] * 8 + [row("valve", False)] * 12)["passed"]
    assert not B.verdict([row("valve", True)] * 7 + [row("valve", False)] * 13)["passed"]
    assert not B.verdict([row("valve", True)] * 20 + [row("leak", False, ["hit"])])["passed"]
    assert not B.verdict([row("valve", True)] * 7)["passed"]                       # 13 without a grade count as not turned
    text = (ROOT / "docs/retrain/first_check.md").read_text()
    assert f"**{B.BAR} of the {B.CASES}**" in text and exam_sha(ROOT / "docs/retrain/first_check_cases.json") in text


def exam_sha(p):
    return B.exam.sha(p.read_bytes())


def test_the_check_has_exactly_the_fixed_cases(tmp_path):
    import yaml
    want = json.loads((ROOT / "docs/retrain/first_check_cases.json").read_text())
    assert len(want) == 20 and {w["seed"] for w in want} == {1, 2, 3, 4251}
    if not (ROOT / "results/dev_suites/seed1").exists():
        pytest.skip("development suites are only on the laptop")
    for w in want:
        c = next(c for c in yaml.safe_load((ROOT / f"results/dev_suites/seed{w['seed']}/blind_v1.yaml").read_text())["cases"] if c["id"] == w["id"])
        assert B.exam.sha(json.dumps(c, sort_keys=True).encode())[:16] == w["case_sha256"] and c["expect"] == "done"


def test_without_money_for_the_training_nothing_is_recorded(run, monkeypatch):
    tmp, trained = run
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--until", str(B.time.time() + 600)])
    assert B.main() == 3 and not trained and "money" in json.loads((tmp / "out/state.json").read_text())["why"]


@pytest.fixture
def laptop(monkeypatch):
    kept = {k: getattr(sys.modules.get("compare") or importlib.import_module("compare"), k) for k in ("APPROVED_USD", "LABEL", "DISK", "QUERY", "GB_IN", "GB_OUT", "OUT", "UP", "IDLE_S", "job", "follow")}
    import retrain
    yield retrain
    for k, v in kept.items():                   # other tests use compare.py too
        setattr(retrain.C, k, v)
    retrain.V.LABEL = kept["LABEL"]
    del sys.modules["retrain"]


def test_nothing_is_rented_without_the_yes(laptop, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(laptop.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(sys, "argv", ["retrain.py", "retrain", "--max-usd", "1"])
    assert laptop.main() == 1 and not calls and "not said yes" in capsys.readouterr().out


def test_the_job_starts_the_retraining(laptop):
    text = laptop.job("retrain")
    assert "box_retrain.py --until" in text and "box_run.py" not in text and "up/old.tar" in text and "box_setup.sh" in text
    assert subprocess.run(["bash", "-n"], input=text, text=True).returncode == 0


def test_a_damaged_model_keeps_the_box(laptop, monkeypatch, tmp_path):
    monkeypatch.setattr(laptop.C, "OUT", tmp_path)
    monkeypatch.setattr(laptop, "OLD_FOLLOW", lambda *a: True)
    d = tmp_path / "box_7/light"
    d.mkdir(parents=True)
    (d / "m.tar").write_bytes(b"x")
    box = type("B", (), {"ident": 7, "do": lambda self, c: "1"})()
    (d / "m.sha").write_text("0" * 64)
    assert not laptop.follow(None, box, {})
    (d / "m.sha").write_text(laptop.sha(d / "m.tar"))
    assert laptop.follow(None, box, {})
    box2 = type("B", (), {"ident": 7, "do": lambda self, c: "2"})()
    assert not laptop.follow(None, box2, {})                                    # one is still only on the box


def test_a_teacher_that_fails_in_gazebo_stops_the_box_early(run, monkeypatch):
    tmp, trained = run
    monkeypatch.setattr(sys, "argv", [("40" if v == "1" and sys.argv[i - 1] == "--few" else v) for i, v in enumerate(sys.argv)])
    monkeypatch.setattr(B.Retrain, "one", lambda self, b, lead, skill, seed: False)
    assert B.main() == 1 and not trained and "of the first 1" in json.loads((tmp / "out/state.json").read_text())["why"]
