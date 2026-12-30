"""Correction examples (subvla_core/takeover.py), offline in the toy simulator. A pass here is not a physics pass."""
import numpy as np
import pytest
from fake_vla import Follower
from test_pilot import BOXES, CFG

from subvla_core import takeover as T
from subvla_core import vla_io as V
from subvla_core.grading import grade_world
from subvla_core.recorder import why_not
from subvla_core.toy_sim import make_toy
from subvla_core.vla_pilot import VlaPilot, load_config

REC = {**load_config()["record"], "bump": 0}
A, S = {n: i for i, n in enumerate(V.ACTION)}, {n: i for i, n in enumerate(V.STATE)}


def make(skill, seed, lead, model=None):
    c = T.case(skill, seed, lead, 0.0)
    rec = T.record(c, make_toy(c, seed, lead == "vla", "winch"), seed, REC, lead, lambda view: VlaPilot(view, model))
    return c, rec, grade_world("mission_v1", c, rec, CFG, BOXES)


@pytest.fixture(autouse=True)
def flags(monkeypatch):
    monkeypatch.setenv("SUBVLA_FLAGS", "vla")


@pytest.mark.parametrize("seed", [1, 2])
def test_arm_out_in_the_wrong_place_is_folded_first(seed):
    c, rec, g = make("close_valve", seed, "arm")
    f = rec["demo"]["frames"]
    assert why_not(rec["demo"], g) is None, (g, rec["events"])
    first, folded = f[0], next(i for i, x in enumerate(f) if T.folded(x["arm"], 4))
    assert not T.folded(first["arm"], 5) and rec["demo"]["taken_at"] > 1
    assert first["action"][A["arm_2"]] == pytest.approx(T.ARM_FOLDED[1], abs=1)                          # the label says: arm in
    out = next(i for i, x in enumerate(f) if i > folded and abs(x["action"][A["arm_2"]] - T.WORK[1]) < 1)
    assert abs(f[out]["state"][S["goal_left"]]) < 0.75 and 0.05 < f[out]["action"][A["point_forward"]] < 0.75     # and out again only at the valve
    assert f[-1]["action"][A["done"]] == 1


def test_close_by_there_is_no_way_back_to_the_look_out_point():
    for seed in (1, 3):
        c, rec, g = make("close_valve", seed, "near")
        f = rec["demo"]["frames"]
        assert why_not(rec["demo"], g) is None, (g, rec["events"])
        start = np.hypot(*f[0]["action"][A["point_forward"]:A["point_left"] + 1])
        assert start < 1.4 and max(np.hypot(*x["action"][A["point_forward"]:A["point_left"] + 1]) for x in f) < max(1.0, start + 0.35)


def test_the_teacher_takes_over_from_a_vla_that_wants_to_ask():
    class Asks(Follower):
        lie = "ask"
    c, rec, g = make("find_leak", 2, "vla", Asks())
    assert why_not(rec["demo"], g) is None, (g, rec["events"])
    assert 0 < rec["demo"]["taken_at"] < 10 and not any(e.get("word") == "ask" for e in rec["events"])


def test_a_vla_that_is_right_to_ask_is_not_corrected():
    class Asks(Follower):
        lie = "ask"
    seed = next(s for s in range(100) if T.case("close_valve", s, "vla", 0.15)["expect"] == "ask")
    c = T.case("close_valve", seed, "vla", 0.15)
    with pytest.raises(T.NothingToCorrect):
        T.record(c, make_toy(c, 1, True, "winch"), 1, REC, "vla", lambda view: VlaPilot(view, Asks()))


def test_the_state_goes_on_from_the_first_pilot():
    """A leak search that was already half done is not started again."""
    c, rec, g = make("find_leak", 6, "vla", Follower())
    f = rec["demo"]["frames"]
    if rec["demo"]["taken_at"] > 25:
        assert f[0]["state"][S["covered"]] > 0
    assert all(b["state"][S["covered"]] >= a["state"][S["covered"]] - 1e-9 for a, b in zip(f, f[1:]))


def test_cases_are_new_and_repeatable():
    from subvla_core import demo_cases
    a, b = T.case("close_valve", 3, "arm", 0.15), T.case("close_valve", 3, "arm", 0.15)
    assert a == b and a["expect"] == "done" and "divers" not in a
    assert T.FIRST > 1000 and a["pipelines"] == demo_cases.case("close_valve", T.FIRST + 3, 0.0)["pipelines"]
