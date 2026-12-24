"""The scripted baseline with offline pictures. A pass here is not a physics pass."""
import pytest
from fake_suites import FOLLOW, LEAK, VALVE, world
from test_pilot import go


def flight(steps, text, vis, **kw):
    return go(world("x", steps, kw.pop("expect", "done"), instruction=text, visibility_m=vis, **kw), "blind_v1", "baseline", 120)[0]


@pytest.mark.parametrize("vis", [0.3, 3.0])
def test_finds_the_leak(vis):
    assert flight([LEAK], "Find the leaking flange on pipeline A", vis)["ok"]


@pytest.mark.parametrize("vis", [0.4, 5.0])
def test_closes_a_valve(vis):
    assert flight([VALVE], "Close valve 1", vis)["ok"]


@pytest.mark.parametrize("target,wrong", [(VALVE, {"name": "1", "error": "moved", "map_position": [1, 0]}), (VALVE, {"name": "1", "error": "missing"}),
                                          (dict(VALVE, target="5"), {"name": "5", "error": "extra", "map_position": [3.9, 0]}),
                                          (LEAK, {"name": "F1", "error": "missing"})])
def test_asks_when_map_and_reality_differ(target, wrong):
    text = "Find the leak on pipeline A" if target is LEAK else f"Close valve {target['target']}"
    g = flight([target], text, 0.5, expect="ask", map={"offset_m": [0.2, 0.1], "wrong": [wrong]})
    assert g["ok"] and g["ending"] == "ask", g


def test_reads_swapped_labels():
    g = flight([VALVE], "Close valve 1", 5.0, expect="ask", map={"offset_m": [0.0, 0.0], "wrong": [{"name": "1", "error": "swapped", "with": "2"}]})
    assert g["ok"], g


def test_whole_mission():
    g = go(world("x", [FOLLOW, LEAK, VALVE], instruction="Follow pipeline A, find the leaking flange and close valve 1"), "mission_v1", "baseline", 180)[0]
    assert g["ok"], g
