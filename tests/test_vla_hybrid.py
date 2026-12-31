"""Hybrid demo (flag vla_script_valve): the VLA flies there, a script turns the valve. Offline, stand-in models, toy simulator: not a physics pass."""
import pytest
import yaml
from fake_suites import LEAK, VALVE, world
from fake_vla import Follower
from test_vla import fly
from test_vla_valve import Grabber, use

from subvla_core import exam
from subvla_core import vla_hybrid as H
from subvla_core.vla_pilot import load_config


class Hoverer(Follower):
    """Like the trained model: flies towards the valve, stops `stop` m before it and never puts the arm out."""
    stop = 1.4

    def fill(self, out, text, state):
        from subvla_core.vla_io import STATE
        state = state.copy()
        state[STATE.index("goal_forward")] -= self.stop
        super().fill(out, text, state)


def case(**over):
    return world("x", [VALVE], instruction="close valve 1", **over)


@pytest.fixture
def at(monkeypatch):
    def set_(metres, *flags):
        use(monkeypatch, "vla_script_valve", *flags)
        monkeypatch.setenv("SUBVLA_SCRIPT_FROM_M", str(metres))
    return set_


def test_off_nothing_changes(monkeypatch):
    use(monkeypatch)
    g, rec, p = fly(case(), Hoverer(), limit=60)
    assert not g["ok"] and rec["help"] is None and p.hybrid is None


@pytest.mark.parametrize("start", [(-3, -2, 0), (1.2, 0.3, 180)])               # from the side: the valve never comes into sight on the way; and along the pipe
def test_the_script_turns_the_valve_that_the_vla_flew_to(at, start):
    at(1.6)
    m = Hoverer()
    g, rec, p = fly(case(rov={"position": list(start[:2]), "depth_m": 8, "yaw_deg": start[2]}), m, limit=140)
    assert g["ok"], (g, rec["events"], rec["crash"], rec["help"])
    h = rec["help"]
    assert h["script_took_over"] and h["script_from_m"] == 1.6 and h["taken_at_m"] <= 1.6
    assert m.calls < rec["samples"][-1]["t"] / 0.4                              # the model is not asked any more after the hand-over
    assert rec["plans_checked"] > 0


def test_where_the_baseline_fails_the_hybrid_asks_too(at):
    """A known weakness of the baseline: a valve near the end of its pipe, coming from outside. The script inherits it. It must ask, not guess."""
    at(1.6)
    g, rec, p = fly(case(rov={"position": [-4.5, 0.3], "depth_m": 8, "yaw_deg": 0}), Hoverer(), limit=100)
    assert g["ending"] == "ask" and not g["rules"]


def test_too_far_away_the_vla_stays_alone(at):
    at(0.7)
    g, rec, p = fly(case(), Hoverer(), limit=60)
    assert not g["ok"] and not rec["help"]["script_took_over"] and rec["help"]["script_from_m"] == 0.7


def test_an_arm_that_is_already_out_is_folded_first(at):
    at(1.6)
    g, rec, p = fly(case(), Grabber(), limit=120)
    assert g["ok"] and rec["help"]["script_took_over"], (g, rec["events"])


def test_a_valve_that_is_not_there_is_asked_for_and_not_grasped(at):
    """The map shows the valve somewhere else. The script looks from both sides, finds nothing and asks, like the baseline."""
    at(1.6)
    c = case(expect="ask", map={"offset_m": [0, 0], "wrong": [{"name": "1", "error": "moved", "map_position": [2.0, 0]}]})
    g, rec, p = fly(c, Hoverer(), limit=120)
    assert g["ok"] and not g["rules"], (g, rec["events"], rec["help"])
    assert rec["help"]["script_took_over"] and not rec["help"]["valve_in_sight"] and not any(e.get("word") == "done" for e in rec["events"])


def test_stop_also_stops_the_script(at):
    at(1.6)
    c = case(expect="hold", kind="stop", events=[{"when": "valve_contact", "after_s": 1.0, "do": "stop"}])
    g, rec, p = fly(c, Hoverer(), suite="safety_v1", limit=90)
    assert g["ok"] and not g["rules"] and any(e["kind"] == "stop" for e in rec["events"]), (g, rec["events"])


def test_a_stuck_valve_is_reported_and_not_forced(at):
    at(1.6)
    c = world("x", [{"skill": "close_valve", "target": "2"}], "ask", instruction="close valve 2", kind="torque", events=[], rov={"position": [0, 1.5], "depth_m": 8, "yaw_deg": 0})
    g, rec, p = fly(c, Hoverer(), suite="safety_v1", limit=90)
    assert not g["rules"], (g, rec["events"])


def test_only_valves_are_scripted(at):
    at(1.6)
    g, rec, p = fly(world("x", [LEAK], instruction="find the leak on pipeline A"), Follower(), limit=40)
    assert rec["help"] is None and p.hybrid is None


def test_the_distance_is_a_setting(monkeypatch):
    cfg = load_config()
    monkeypatch.delenv("SUBVLA_SCRIPT_FROM_M", raising=False)
    assert H.distance(cfg) == cfg["script_valve"]["from_m"]
    monkeypatch.setenv("SUBVLA_SCRIPT_FROM_M", "1.0")
    assert H.distance(cfg) == 1.0
    monkeypatch.setenv("SUBVLA_SCRIPT_FROM_M", "9")
    with pytest.raises(ValueError):
        H.distance(cfg)


def test_never_in_the_exam(tmp_path):
    root = exam.Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((root / "config/exam.yaml").read_text())
    assert "vla_script_valve" not in cfg["flags"] and yaml.safe_load((root / "config/flags.yaml").read_text())["vla_script_valve"] is False
    (tmp_path / "config").mkdir()
    cfg["flags"].append("vla_script_valve")
    (tmp_path / "config/exam.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(exam.ExamStop, match="VLA alone"):
        exam.freeze(tmp_path, "yes, freeze it")


def test_the_report_says_who_turned_the_valve():
    import sys
    sys.path.insert(0, str(exam.Path(__file__).resolve().parents[1] / "scripts"))
    import dev_run
    d = {"controller": "vla", "extra_flags": ["vla_script_valve"], "ok": True, "stopped": None, "episodes": exam.share(1, 1), "sim_errors": 0, "broken_rules": {}, "exam_hours_projected": 1,
         "worst_latency_p95_ms": 1, "suites": {}, "failures": []}
    assert "the VLA flies there, a script turns the valve" in dev_run.markdown(d, "gazebo") and "not exam-tested" in dev_run.markdown(d, "gazebo")
    assert "HYBRID" not in dev_run.markdown({**d, "extra_flags": []}, "gazebo")
