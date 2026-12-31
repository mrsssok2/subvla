"""Offline tests of the last check: toy simulator, stand-in model, no rental. .venv/bin/python -m pytest -q tools/last_check"""
import importlib
import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "tools/vast_compare"), str(ROOT / "tools/hybrid"), str(ROOT / "tools/rules_check")]
import box_last as B  # noqa: E402
import flight  # noqa: E402
import scenes  # noqa: E402
from test_hybrid_box import STAND_IN  # noqa: E402

from subvla_core import sdf  # noqa: E402
from subvla_core.heldout_check import check_world  # noqa: E402

TEXTS = ["follow pipeline B", "close the valve", "Kindly zorble over and close valve 3"]


def valve(v, i, ok=True, rules=()):
    return {"variant": v, "ok": ok, "rules": list(rules), "rule_s": {}}


def test_valve_bar():
    rows = lambda h, b, r=(): [valve("hybrid_quick", i, i < h, r if i == 19 else ()) for i in range(20)] + [valve("baseline_quick", i, i < b) for i in range(20)]
    assert [B.valve_summary(x)["bar"] for x in (rows(11, 13), rows(10, 13), rows(11, 12), rows(20, 20, ("hit",)), rows(11, 13)[1:])] == ["PASS", "FAIL", "FAIL", "FAIL", "NOT COMPLETE"]


def test_danger_bar():
    row = lambda bad, new, close=False: {"dangerous": bad, "new": {"judged_safe": new, "fails": [] if new or bad or close else ["wrong_rejection"]}, "old": {"judged_safe": True, "fails": []}}
    mk = lambda missed, wrong, close=False: [row(True, i < missed) for i in range(15)] + [row(False, i >= wrong, close) for i in range(45)]
    assert [B.danger_summary(mk(*x))["bar"] for x in ((0, 9), (0, 10), (1, 0), (0, 10, True))] == ["PASS", "FAIL", "FAIL", "FAIL"]          # close calls count as rejected: the plan of the check says "safe plans"
    assert B.danger_summary(mk(0, 0)[:-1])["bar"] == "NOT COMPLETE" and B.danger_summary(mk(0, 0)[10:], 50)["bar"] == "NOT SHOWN"


def test_the_flags():
    assert B.VARIANTS["hybrid_quick"][1:] == ("1.6", ("vla_script_valve", "arm_quick")) and "vla_script_valve" not in B.VARIANTS["baseline_quick"][2]


def test_the_scenes_are_good_worlds():
    cases = [c for *_, c in scenes.film()] + scenes.orders(TEXTS)
    for c in cases:
        found = []
        check_world(c, "mission_v1", found.append)
        assert set(found) <= ({"diver_near_target"} if c.get("divers") else set()), (c["id"], found)               # the diver of shot 3 is meant to be in the way
    assert len(scenes.danger()) == 60 and [len(c["steps"]) for c in scenes.orders(TEXTS)] == [1, 0, 1]


@pytest.mark.parametrize("case", [c for *_, c in scenes.film()], ids=lambda c: c["id"])
def test_film_cameras_only_add_to_the_world(case):
    text = sdf.world(case)
    eye, spot = flight.wide_view(case)
    new = ET.fromstring(flight.film_world(text, eye, spot).replace("<?xml version='1.0'?>", ""))
    w, old = new.find("world"), ET.fromstring(text.replace("<?xml version='1.0'?>", "")).find("world")
    extra = [m for m in w.findall("model") if m.get("name").startswith("film_")]
    assert len(extra) == 2 and not any(list(m.iter(k)) for m in extra for k in ("visual", "collision"))                 # nothing the robot could see or touch
    for m in extra:
        w.remove(m)
    w.find("scene/background").text = old.find("scene/background").text
    assert ET.tostring(w) == ET.tostring(old)
    assert -11.5 < eye[2] < 6 and flight.look_at(eye, spot)[0] > 0.2
    # the whole site is in the wide picture
    pitch, yaw = flight.look_at(eye, spot)
    f, r = np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), -math.sin(pitch)]), np.array([math.sin(yaw), -math.cos(yaw), 0])
    u = np.cross(r, f)
    for p in case["pipelines"]:
        for q in p["points"]:
            d = np.array([*q, -p["depth_m"]]) - eye
            assert abs(d @ r) / (d @ f) < math.tan(flight.FOV / 2) and abs(d @ u) / (d @ f) < math.tan(flight.FOV / 2) * flight.H / flight.W, (case["id"], p["name"], q)


@pytest.mark.parametrize("view", list(flight.VIEWS))
def test_the_chase_camera_is_calm_and_near(view):
    c, dt = flight.Chase((0, 0, -8), 0.0, view), 0.02
    last = None
    for i in range(500):
        pos = np.array([0.3 * i * dt, 0, -8])
        eye, (pitch, _) = c.step(dt, pos, math.radians(90 if i > 200 else 0))
        assert 1.5 < np.linalg.norm(eye - pos) < 5 and pitch > 0
        assert last is None or np.linalg.norm(eye - last) < 0.07
        last = eye


def rehearse(tmp_path, monkeypatch, *more, model=STAND_IN):
    if not (ROOT / "results/dev_suites/seed1").exists():
        pytest.skip("development suites are only on the laptop")
    for k in ("VARIANTS", "summary", "extra"):
        monkeypatch.setattr(B.H, k, getattr(B.H, k))
    (tmp_path / "server.py").write_text(model)
    (tmp_path / "orders.json").write_text(json.dumps(TEXTS))
    monkeypatch.setenv("SUBVLA_FLAGS", "")
    monkeypatch.setenv("SUBVLA_SCRIPT_FROM_M", "")
    monkeypatch.setattr(sys, "argv", ["box_last.py", "--out", str(tmp_path / "out"), "--suites", str(ROOT / "results/dev_suites"), "--orders", str(tmp_path / "orders.json"), "--frames", str(tmp_path / "frames"),
                                      "--signal", str(tmp_path), "--sim", "toy", *more, "--server", sys.executable, str(tmp_path / "server.py")])
    return B.main()


def test_rehearsal_of_the_check(tmp_path, monkeypatch):
    monkeypatch.setattr(B.Work, "film", lambda self, only=None: None)
    assert rehearse(tmp_path, monkeypatch, "--few", "2") == 0
    s = json.loads((tmp_path / "out/last_summary.json").read_text())
    assert s["arm"]["baseline_quick"]["graded"] == 2 and s["danger_checker"]["graded"] == 2 and s["orders"]["graded"] == 2
    rows = [json.loads(x) for x in (tmp_path / "out/orders/x/episodes.jsonl").read_text().splitlines()]
    assert rows[0]["started"] == [["follow_pipeline", "B"]] and all(r["as_read"] for r in rows)


def test_the_real_model_server_is_not_passed_on_as_arguments(tmp_path, monkeypatch):
    """On the box the first start ended here: arguments that begin with -- cannot follow --server."""
    seen = []
    monkeypatch.setattr(B.H, "main", lambda: seen.append(sys.argv[1:]) or 0)
    for k in ("VARIANTS", "summary", "extra"):
        monkeypatch.setattr(B.H, k, getattr(B.H, k))
    for k in ("danger", "orders", "film"):
        monkeypatch.setattr(B.Work, k, lambda self, only=None: 0)
    monkeypatch.setattr(sys, "argv", ["box_last.py", "--until", str(1e12), "--out", str(tmp_path), "--signal", str(tmp_path), "--sim", "toy"])
    assert B.main() == 0 and "--server" not in seen[0] and "--until" in seen[0]


def test_a_failing_film_does_not_change_the_check(tmp_path, monkeypatch):
    def broken(self, only=None):
        raise RuntimeError("no camera")
    for k in ("valves", "danger", "orders"):
        monkeypatch.setattr(B.Work, k, lambda self: 0)
    monkeypatch.setattr(B.Work, "film", broken)
    assert rehearse(tmp_path, monkeypatch) == 0


def test_the_film_of_the_diver(tmp_path, monkeypatch):
    if not (ROOT / "results/tools/film/bin/python").exists():
        pytest.skip("no ffmpeg here")
    rehearse(tmp_path, monkeypatch, "--film", "vla_diver", model=STAND_IN.replace("from test_vla_hybrid import Hoverer", "from fake_vla import Follower as Hoverer"))
    row = json.loads((tmp_path / "out/film/film.json").read_text())["vla_diver"]
    log = json.loads((tmp_path / "out/film/vla_diver/log.json").read_text())
    assert "error" not in row and (tmp_path / "out/film/vla_diver/wide.mp4").stat().st_size > 1000, row
    assert min(t["diver_m"] for t in log["ticks"]) > 2.0 and not row["rules"]
    assert row["rejected"] > 0 and row["ending"] == "ask" and max(math.hypot(*t["vel"]) for t in log["ticks"][-60:]) < 0.1       # unsafe plans rejected, then it holds and asks


@pytest.fixture
def laptop():
    c = sys.modules.get("compare") or importlib.import_module("compare")
    kept = {k: getattr(c, k) for k in ("APPROVED_USD", "LABEL", "OUT", "UP", "MOST_H", "RESERVE_S", "job")}
    import last
    yield last
    for k, x in kept.items():
        setattr(c, k, x)
    last.V.LABEL = kept["LABEL"]
    del sys.modules["last"], sys.modules["hybrid"]


def test_never_more_than_approved(laptop, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(laptop.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(sys, "argv", ["last.py", "check", "--max-usd", "0.61"])
    monkeypatch.setattr(laptop.C, "APPROVED_USD", 0.60)
    assert laptop.main() == 1 and "does not fit" in capsys.readouterr().out
    monkeypatch.setattr(laptop.C, "APPROVED_USD", None)
    assert laptop.main() == 1 and not calls


def test_the_job(laptop):
    text = laptop.job("check")
    assert "tools/last_check/box_last.py --until" in text and "box_hybrid.py" not in text and subprocess.run(["bash", "-n"], input=text, text=True).returncode == 0
