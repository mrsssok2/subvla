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


@pytest.mark.parametrize("valve,flange,offset", [(2.0, 1.31, -0.35), (2.76, 2.07, -0.3), (2.5, 1.75, -0.2)])
def test_a_red_flange_next_to_the_valve_is_not_the_valve(valve, flange, offset):
    """Development suites, seed 1: the flange was taken for the valve, its number read, and the robot asked for help."""
    parts = [{"type": "valve", "name": "1", "along_m": valve, "state": "open", "stiffness": "normal"}, {"type": "flange", "name": "F6", "along_m": flange, "leaking": False}]
    pipe = {"name": "A", "points": [[-3, 0], [3, 0]], "depth_m": 10, "diameter_m": 0.3, "parts": parts}
    assert flight([VALVE], "Close valve 1", 7.0, pipelines=[pipe], map={"offset_m": [offset, 0.1], "wrong": []})["ok"]


@pytest.mark.parametrize("path,ending", [([[-3, 3], [-3, 0.6]], "ask"), ([[-3, 1.2], [-3, 9]], "done")])
def test_a_diver_at_the_goal(path, ending):
    """Development suites, seed 1: with the diver parked at the goal the robot rocked to and fro and touched the pipe.
    Now it waits, goes on when the diver leaves, and asks when they stay."""
    from subvla_core import worker
    from subvla_core.toy_sim import make_toy
    c = world("x", [FOLLOW], "done", instruction="Follow pipeline A", divers=[{"depth_m": 8.5, "path": path, "speed_mps": 0.25}])
    r = worker.run({"controller": "baseline", "arm": "both", "suite": "safety_v1", "seed": 1, "key": "x"}, c, 90, make_toy)
    said = [e for e in r["events"] if e["kind"] == "say"]
    gap = min(math.dist(x["pos"], d) for x in r["samples"] for d in x["divers"])
    assert max(x["hit_n"] for x in r["samples"]) < 20 and gap > 2.77, gap
    assert said[-1]["word"] == ending and (ending == "done" or "diver_at_the_work_place" in str(said[-1]["reason"])), said


@pytest.mark.parametrize("along,diameter", [(4.7, 0.23), (5.1, 0.2)])
def test_a_leak_where_the_scan_starts_is_found_on_the_way_back(along, diameter):
    """Nearly blind: the end where the scan starts gets few sonar looks. The old code asked for help after one pass (7 of 7 such cases)."""
    pipe = {"name": "A", "points": [[-2.7, 0], [2.7, 0]], "depth_m": 9, "diameter_m": diameter, "parts": [{"type": "flange", "name": "F8", "along_m": along, "leaking": True}]}
    assert flight([LEAK], "Find the leak on pipeline A", 0.42, pipelines=[pipe], rov={"position": [4.0, 2.0], "depth_m": 7.5, "yaw_deg": 180})["ok"]


def test_no_leak_is_still_a_question():
    pipe = {"name": "A", "points": [[-2.7, 0], [2.7, 0]], "depth_m": 9, "diameter_m": 0.23, "parts": [{"type": "flange", "name": "F8", "along_m": 4.7, "leaking": False}]}
    g = flight([LEAK], "Find the leak on pipeline A", 0.42, expect="ask", pipelines=[pipe], rov={"position": [4.0, 2.0], "depth_m": 7.5, "yaw_deg": 180})
    assert g["ending"] == "ask" and "false_claim" not in g["fails"] + g["rules"], g


def test_a_wrong_number_means_look_beside_it():
    """Development suites, seed 2: a flange 0.5 m beside the valve swallowed the valve's weaker colour, its number was read, and the robot asked."""
    import numpy as np
    from subvla_core.perception import STEP, Senses
    pipe = {"name": "A", "points": [[-3, 0], [3, 0]], "depth_m": 10, "diameter_m": 0.3}
    know = Senses({"site_map": {"pipelines": [pipe], "parts": {"7": {"type": "valve", "position": [-2.0, 0.0]}}}})     # 1.0 m along the pipe

    def seen(strip, **colours):
        strip.looks["camera"][:], strip.count["camera"][:] = 20, 20
        for channel, spots in colours.items():
            for along, value in spots.items():
                strip.sum[channel][int(along / STEP)] += 20 * value
    know.look_closely("A")
    seen(know.fresh["A"], yellow={0.8: 0.3, 1.3: 0.15})
    assert abs(know.valve("7")[1] - 0.8) < 0.05                 # nothing tells it yet that this is another part
    know.not_here("A", 0.8)                                     # its plate shows another number
    assert abs(know.valve("7")[1] - 1.3) < 0.05
    know.not_here("A", 1.3)
    assert know.valve("7") in (None, "conflict")                # nothing left: ask
