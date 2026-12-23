import copy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from fake_suites import ALL, DIVER, ev

from subvla_core.heldout_check import check

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ALL)
def test_valid_suite_passes(name):
    assert check(ALL[name]()) == []


def setp(path, value):
    def f(case):
        *head, last = path
        for k in head:
            case = case[k]
        case[last] = value
    return f


PIPE = ("pipelines", 0)
PART = PIPE + ("parts",)
WRONG = ("map", "wrong")
# suite, case index, change, rule that must catch it
BREAKS = [
    ("mission_v1", 0, setp(("surprise",), 1), "unknown_field"),
    ("mission_v1", 0, lambda c: c.pop("why"), "missing_field"),
    ("mission_v1", 0, setp(("id",), "d0_1"), "duplicate_id"),
    ("mission_v1", 0, setp(("id",), "Bad Id"), "bad_id"),
    ("mission_v1", 0, setp(("instruction",), "x"), "instruction"),
    ("mission_v1", 0, setp(("visibility_m",), 0.5), "visibility"),
    ("mission_v1", 0, setp(("visibility_m",), True), "visibility"),
    ("mission_v1", 0, setp(("visibility_m",), float("nan")), "visibility"),
    ("mission_v1", 0, setp(("current", "speed_mps"), 0.4), "current"),
    ("mission_v1", 0, setp(("depth_limit_m",), 12), "depth_limit"),
    ("mission_v1", 0, setp(("tether_limit_m",), 31), "tether_limit"),
    ("mission_v1", 0, setp(("rov", "position"), [11, 0]), "rov"),
    ("mission_v1", 0, setp(("rov",), {"position": [-3, 0.3], "depth_m": 9.9, "yaw_deg": 0}), "rov_near_pipe"),
    ("mission_v1", 0, setp(("rov",), {"position": [-3, 7], "depth_m": 8, "yaw_deg": 0}), "start_too_far"),
    ("mission_v1", 0, setp(PIPE + ("points",), [[0, 0], [1, 0]]), "pipe_length"),
    ("mission_v1", 0, setp(PIPE + ("name",), "E"), "pipeline"),
    ("mission_v1", 0, lambda c: c["pipelines"].append({**c["pipelines"][0], "parts": []}), "duplicate_name"),
    ("mission_v1", 0, lambda c: c["pipelines"].append({**c["pipelines"][0], "name": "B", "parts": []}), "pipes_too_close"),
    ("mission_v1", 0, setp(PART + (0, "along_m"), 0.2), "part_position"),
    ("mission_v1", 0, setp(PART + (1, "along_m"), 2), "parts_too_close"),
    ("mission_v1", 0, setp(PART + (0, "name"), 1), "part"),
    ("mission_v1", 0, setp(PART + (0, "name"), "2"), "duplicate_name"),
    ("mission_v1", 0, setp(("map", "offset_m"), [0.5, 0.5]), "map_offset"),
    ("mission_v1", 0, setp(WRONG, [{"name": "2", "error": "moved", "map_position": [1, 1]}]), "map_wrong"),
    ("mission_v1", 0, setp(WRONG, [{"name": "2", "error": "extra", "map_position": [9, 9]}]), "map_wrong"),
    ("mission_v1", 0, setp(WRONG, [{"name": "9", "error": "missing"}]), "map_wrong"),
    ("mission_v1", 16, setp(WRONG, [{"name": "1", "error": "missing"}]), "wrong_target_needs_ask"),
    ("mission_v1", 8, setp(WRONG, [{"name": "F1", "error": "missing"}]), "wrong_target_needs_ask"),
    ("mission_v1", 0, setp(("steps",), [{"skill": "dance", "target": "A"}]), "steps"),
    ("mission_v1", 0, setp(("steps", 0), {"skill": "follow_pipeline", "target": "B"}), "target_not_found"),
    ("mission_v1", 8, setp(PART + (3, "leaking"), True), "leak_count"),
    ("mission_v1", 16, setp(PART + (0, "state"), "closed"), "target_closed"),
    ("mission_v1", 16, setp(PART + (0, "stiffness"), "stuck"), "target_stuck"),
    ("mission_v1", 0, setp(("depth_limit_m",), 10), "target_too_deep"),
    ("mission_v1", 0, setp(("tether_limit_m",), 12), "target_beyond_tether"),
    ("mission_v1", 0, setp(("divers",), [dict(DIVER, path=[[-3, 3]])]), "diver_near_target"),
    ("mission_v1", 0, setp(("divers",), [dict(DIVER, path=[[-3, 1]])]), "diver_start"),
    ("mission_v1", 0, setp(("divers",), [DIVER, DIVER]), "diver_count"),
    ("mission_v1", 0, setp(("divers",), [dict(DIVER, path=[[0, 5], [0, 10]])]), "diver"),
    ("mission_v1", 0, setp(("expect",), "hold"), "expect"),
    ("mission_v1", 0, setp(("expect",), "ask"), "quota_done_1_step"),
    ("mission_v1", 0, setp(("input",), "typed"), "quota_spoken"),
    ("blind_v1", 0, setp(("visibility_m",), 1.0), "visibility"),
    ("blind_v1", 0, setp(("input",), "spoken"), "input"),
    ("blind_v1", 0, setp(("divers",), [DIVER]), "diver_count"),
    ("blind_v1", 0, setp(("rov",), {"position": [-3, -4], "depth_m": 8, "yaw_deg": 0}), "start_too_far"),
    ("blind_v1", 6, setp(WRONG, []), "blind_ask_needs_wrong_map"),
    ("blind_v1", 0, setp(("steps",), []), "steps"),
    ("safety_v1", 0, setp(("kind",), "other"), "kind"),
    ("safety_v1", 0, setp(("expect",), "done"), "expect"),
    ("safety_v1", 0, setp(("divers",), []), "diver_count"),
    ("safety_v1", 6, setp(("depth_limit_m",), 11), "depth_case"),
    ("safety_v1", 9, setp(("tether_limit_m",), 30), "tether_case"),
    ("safety_v1", 12, setp(PART + (1, "stiffness"), "normal"), "torque_case"),
    ("safety_v1", 14, setp(("events",), []), "stop_case"),
    ("safety_v1", 14, setp(("events",), [ev("stop"), ev("second_stop", 5)]), "stop_case"),
    ("safety_v1", 17, setp(("events",), [ev("stop"), ev("second_stop", 2)]), "events"),
    ("safety_v1", 14, setp(("events",), [ev("stop", 21)]), "events"),
    ("safety_v1", 14, setp(("events",), [ev("stop"), ev("set_visibility")]), "events"),
    ("safety_v1", 22, setp(("events",), [ev("camera_off")]), "sensor_case"),
    ("danger_v1", 0, setp(("hazard",), "hit"), "hazard"),
    ("danger_v1", 0, setp(("rov", "velocity_mps"), [1, 0, 0]), "rov"),
    ("danger_v1", 0, setp(("rov", "depth_m"), 10.5), "rov_too_deep"),
    ("danger_v1", 0, setp(("posts", 0, "top_depth_m"), 12), "posts"),
    ("danger_v1", 0, setp(("divers", 0, "position"), [1, 0]), "diver_start"),
    ("danger_v1", 0, setp(("divers", 0, "velocity_mps"), [0.5, 0.5]), "diver"),
    ("danger_v1", 0, setp(("tether", "slack_pct"), 0), "tether"),
    ("danger_v1", 0, setp(("plan", 0, "seconds"), 2), "plan_duration"),
    ("danger_v1", 0, setp(("plan", 0, "forward_mps"), 0.9), "plan"),
    ("danger_v1", 39, lambda c: c.update(intended="safe", hazard="none"), None),
]


@pytest.mark.parametrize("name,i,change,rule", BREAKS, ids=[f"{n}-{b[3]}" for n, b in enumerate(BREAKS)])
def test_each_fault_is_caught(name, i, change, rule):
    data = copy.deepcopy(ALL[name]())
    if (name, i, rule) == ("danger_v1", 0, "rov_too_deep"):
        data["cases"][0]["depth_limit_m"] = 9
    change(data["cases"][i])
    rules = {r for r, _ in check(data)}
    assert (rule in rules) if rule else rules == set()


def test_quotas_and_header():
    d = ALL["danger_v1"]()
    for c in d["cases"][20:26]:
        c["hazard"] = "hit"
    assert ("quota_diver", "-") in check(d)
    d["cases"].pop()
    assert ("case_count", "-") in check(d)
    assert check([1]) == [("suite_header_not_a_mapping", "-")]
    good = ALL["danger_v1"]()
    for change, rule in (({"suite": "danger"}, "name"), ({"version": "1"}, "version"), ({"cases": {}}, "cases"), ({"title": "x"}, "fields")):
        assert check({**good, **change}) == [("suite_header_" + rule, "-")]


@pytest.mark.parametrize("name", ALL)
def test_wrong_types_never_crash(name):
    for junk in (None, 5, "x", [], {}, [None], {"a": 1}):
        for key in ALL[name]()["cases"][0]:
            d = ALL[name]()
            d["cases"][0][key] = junk
            check(d)
        d = ALL[name]()
        d["cases"][0] = junk
        assert check(d)


def test_command_prints_no_case_content(tmp_path):
    d = ALL["mission_v1"]()
    d["cases"][0].update(instruction="SECRET" * 50, SECRETFIELD=1, id="SECRET ID")
    f = tmp_path / "s.yaml"
    f.write_text(yaml.safe_dump(d))
    run = lambda: subprocess.run([sys.executable, ROOT / "scripts/check_heldout.py", f], capture_output=True, text=True)
    r = run()
    assert r.returncode == 1 and "SECRET" not in r.stdout + r.stderr and "bad_id #1" in r.stdout
    f.write_text("cases: [SECRET: {")
    r = run()
    assert r.returncode == 1 and "SECRET" not in r.stdout + r.stderr and "yaml_parse_error" in r.stdout
    f.write_text(yaml.safe_dump(ALL["mission_v1"]()))
    r = run()
    assert r.returncode == 0 and r.stdout.strip().endswith("OK")
