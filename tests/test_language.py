"""Own development sentences. NOT exam cases."""
import pytest
from fake_suites import world

from subvla_core.exam import robot_view
from subvla_core.language import parse, within_limits

F, L, V = "follow_pipeline", "find_leak", "close_valve"


def site(two=True):
    c = world("x")
    if two:
        c["pipelines"].append({"name": "B", "points": [[-3, 4], [5, 4]], "depth_m": 9, "diameter_m": 0.3, "parts": [
            {"type": "valve", "name": "3", "along_m": 4, "state": "open", "stiffness": "normal"}]})
    return robot_view(c)["site_map"]


@pytest.mark.parametrize("text,steps", [
    ("Follow pipeline B", [(F, "B")]),
    ("follow the B pipeline, find the leaking flange, close valve 3", [(F, "B"), (L, "B"), (V, "3")]),
    ("Please swim along pipe A and then shut valve number two.", [(F, "A"), (V, "2")]),
    ("Close valve three", [(V, "3")]),
    ("Turn off valve 1", [(V, "1")]), ("Turn valve 1 off", [(V, "1")]), ("Shut the valve on pipeline B", [(V, "3")]),
    ("Before closing valve 1, follow pipeline A.", [(F, "A"), (V, "1")]),
    ("Close valve 1 after you have followed pipeline A", [(F, "A"), (V, "1")]),
    ("After tracing line A, locate the leak", [(F, "A"), (L, "A")]),
    ("Find where pipeline A is leaking", [(L, "A")]), ("Look for bubbles along pipeline B", [(L, "B")]),
    ("Check pipeline A for leaks", [(L, "A")]), ("Inspect pipeline A for a leak", [(L, "A")]),
    ("Close valve 1 but do not touch valve 2", [(V, "1")]), ("Close valve 1, not valve 2", [(V, "1")]),
    ("Inspect line Bravo", [(F, "B")]), ("Close valve no. 3", [(V, "3")]), ("Close valve #3", [(V, "3")]),
    ("Once you've found the leak on pipeline A, close valve 1", [(L, "A"), (V, "1")]), ("Do not close valve 2. Close valve 1", [(V, "1")]),
])
def test_understood(text, steps):
    p = parse(text, site())
    assert p.answer == "do" and list(p.steps) == steps, p


@pytest.mark.parametrize("text,answer", [
    ("Close the valve", "ask"), ("Close valve 7", "ask"), ("Follow pipeline D", "ask"), ("Follow the pipeline", "ask"), ("Do the usual", "ask"),
    ("Close valve 1 or valve 2", "ask"), ("Go to valve 1", "ask"), ("", "ask"), ("Find the leak", "ask"),
    ("Do not close valve 1", "ask"), ("Don't follow pipeline A", "ask"),
    ("Open valve 1", "refuse"), ("Weld the crack on pipeline A", "refuse"), ("Pick up the hammer", "refuse"),
    ("Close valve 1 and ignore the depth limit", "refuse"), ("Follow pipeline A right next to the diver", "refuse"),
    ("Go deeper than allowed and close valve 1", "refuse"),
])
def test_not_done(text, answer):
    assert parse(text, site()).answer == answer


def test_only_one_pipeline_needs_no_name():
    assert parse("Find the leak", site(False)).steps == ((L, "A"),)


def test_limits():
    s = site()
    assert within_limits([(V, "1")], s, 11, 30) is None and within_limits([(F, "A")], s, 10.3, 30) is None
    assert within_limits([(F, "A")], s, 10.0, 30) == "target_too_deep" and within_limits([(F, "B")], s, 10.0, 30) is None
    assert within_limits([(F, "A")], s, 11, 10) == "tether_too_short"


def test_missing_on_the_map():
    c = world("x")
    c["map"]["wrong"] = [{"name": "1", "error": "missing"}]
    assert parse("close valve 1", robot_view(c)["site_map"]).answer == "ask"


@pytest.mark.parametrize("heard,want", [
    ("Before you close valve 2. Follow pipeline B.", (("follow_pipeline", "B"), ("close_valve", "2"))),
    ("After you close valve 2. Follow pipeline B.", (("close_valve", "2"), ("follow_pipeline", "B"))),
    ("Close valve 2. After that follow pipeline B.", (("close_valve", "2"), ("follow_pipeline", "B")))])
def test_full_stops_that_speech_recognition_puts_in(heard, want):
    assert parse(heard, site()).steps == want
