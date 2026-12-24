"""The scripted baseline with offline pictures. A pass here is not a physics pass."""
import math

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


# ---- leaks (from development flights with seeds 200 to 223, 2026-12-24)
@pytest.mark.parametrize("seed", [200, 206, 215, 222])
def test_leak_is_not_claimed_from_a_plain_echo_and_not_missed_near_the_start(seed):
    """200, 206: a flange's echo was called a leak. 215, 222: the leak lies near the end where the scan starts."""
    from subvla_core import dev_cases, worker
    from subvla_core.heldout_check import at
    from subvla_core.toy_sim import make_toy
    c = dev_cases.mission("l", seed)
    r = worker.run({"controller": "baseline", "arm": "both", "suite": "blind_v1", "seed": seed, "key": "x"}, c, 90, make_toy)
    p = c["pipelines"][0]
    q = next(q for q in p["parts"] if q.get("leaking"))
    said = next(e for e in r["events"] if e["kind"] == "report")
    assert said["flange"] == q["name"] and math.dist(said["position"][:2], at(p["points"], q["along_m"])) < 0.5
