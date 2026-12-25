"""VLA pipeline, offline: labels, link, pilot, episode. The "models" are stand-ins (fake_vla.py): no pass here says anything about skill."""
import threading

import numpy as np
import pytest
from fake_suites import DIVER, FOLLOW, LEAK, VALVE, ev, world
from fake_vla import Follower, Playback
from test_pilot import BOXES, CFG

from subvla_core import demo_cases, sonar, water
from subvla_core import vla_io as V
from subvla_core.episode import Episode
from subvla_core.exam import robot_view
from subvla_core.grading import grade_world
from subvla_core.messages import RobotState
from subvla_core.recorder import make_pictures, read_pictures, record_demo, why_not
from subvla_core.rov import ARM_FOLDED, JAW_OPEN
from subvla_core.toy_sim import make_toy
from subvla_core.vla_link import Client, LinkError, serve
from subvla_core.vla_pilot import VlaPilot, load_config
from subvla_core.worker import run

REC = {**load_config()["record"], "bump": 0}
JOINTS = {"arm": ARM_FOLDED, "wrist": 0.0, "jaw": JAW_OPEN, "R": np.eye(3)}


@pytest.fixture(autouse=True)
def flags(monkeypatch):
    monkeypatch.setenv("SUBVLA_FLAGS", "vla,danger_checker")


def fly(case, model, suite="mission_v1", limit=60, sim=None, **kw):
    sim = sim or make_toy(case, 1, True, "winch")
    p = VlaPilot(robot_view(case), model, **{k: v for k, v in kw.items() if k == "use"})
    rec = Episode(sim, case, p, limit_s=limit, **kw).run()
    return grade_world(suite, case, rec, CFG, BOXES), rec, p


def demo(skill, seed, **kw):
    c = demo_cases.case(skill, seed)
    rec = record_demo(c, make_toy(c, seed, False, "winch"), seed, {**REC, **kw})
    return c, rec, grade_world("mission_v1", c, rec, CFG, BOXES)


def test_answer_time_counts_only_the_looks_with_a_new_plan():
    """10 looks per second, a new plan every 0.4 s: the quick looks in between must not hide a slow model."""
    import time

    class Slow(Follower):
        def plans(self, *a, **k):
            time.sleep(0.02)
            return super().plans(*a, **k)
    _, rec, _ = fly(world("x", [FOLLOW], instruction="follow pipeline A"), Slow(), limit=6)
    assert rec["latency_p50_ms"] >= 20


# ---- what the model sees
def test_state_uses_the_map_and_never_the_truth():
    c = world("x", [VALVE])
    c["map"]["wrong"] = [{"name": "1", "error": "moved", "map_position": [3, 0]}]
    tr = V.Tracker(robot_view(c)["site_map"], "close_valve", "1")
    s = RobotState(0.0, (0.0, 0.0, 9.0), 90.0, (0.0, 0.2, 0.0))
    tr.update(s, JOINTS)
    x = dict(zip(V.STATE, tr.vector(s, JOINTS, [])))
    assert (x["goal_forward"], x["goal_left"], x["goal_up"]) == pytest.approx((0, -3, -1), abs=1e-5) and x["speed_forward"] == pytest.approx(0.2)
    assert x["diver_forward"] == x["diver_left"] == x["diver_up"] == 0 and x["jaw"] == 1


def test_goal_moves_along_the_pipe_and_does_not_cut_a_bend():
    c = world("x", [FOLLOW])
    c["pipelines"][0]["points"] = [[0, 0], [4, 0], [4, 1.6], [0, 1.6]]
    tr = V.Tracker(robot_view(c)["site_map"], "follow_pipeline", "A")
    seen = []
    for i, (x, y) in enumerate([(-1, 0)] + [(k * 0.25, 0) for k in range(17)] + [(4, k * 0.2) for k in range(9)] + [(4 - k * 0.25, 1.6) for k in range(17)]):
        tr.update(RobotState(i * 0.5, (x, y, 9.4), 0.0, (0.4, 0, 0)), JOINTS)
        seen.append(tr.covered)
    assert seen[0] == 0 and seen == sorted(seen) and seen[9] == pytest.approx(2 / 9.6, abs=0.02) and seen[-1] > 0.98


def test_pictures_have_the_sizes_and_missing_ones_are_black():
    p = V.pictures({"sonar": np.eye(sonar.BINS, sonar.BEAMS, dtype=np.float32)})
    assert {k: v.shape for k, v in p.items()} == V.SHAPES and not p["front"].any() and p["sonar"][-1, 0, 0] == 255      # near = bottom
    with pytest.raises(ValueError):
        V.pictures({"front": np.zeros((3, 3, 3))})


def test_training_noise_is_the_noise_of_flying():
    r = np.random.default_rng(0)
    ranges, echo = np.full((sonar.ROWS, sonar.BEAMS), 2.0), np.full((sonar.ROWS, sonar.BEAMS), 0.7)
    flown = np.stack([V.pictures({"sonar": sonar.picture(ranges, echo, r)})["sonar"] for _ in range(20)]) / 255
    clean = V.pictures({"sonar": sonar.picture(ranges, echo, None)})["sonar"] / 255
    trained = np.stack([V.add_noise("sonar", clean, r) for _ in range(20)])
    assert np.array_equal(sonar.picture(ranges, echo, None), sonar.picture(ranges, echo, None))
    for part in (np.s_[:, 119:121, 5:-5], np.s_[:, :60]):
        assert trained[part].mean() == pytest.approx(flown[part].mean(), abs=0.01) and trained[part].std() == pytest.approx(flown[part].std(), rel=0.06)
    rgb, d = np.full((192, 256, 3), 0.5), np.full((192, 256), 1.0)
    a, b = water.murk(rgb, d, 3, r), V.add_noise("front", water.murk(rgb, d, 3), r)
    assert a.mean() == pytest.approx(b.mean(), abs=1e-3) and a.std((0, 1)) == pytest.approx(b.std((0, 1)), rel=0.05)


def test_sensors_go_missing_but_never_both():
    r, img = np.random.default_rng(1), {k: np.ones(s, np.float32) for k, s in V.SHAPES.items()}
    cfg = load_config()["dropout"]
    gone = [V.drop_sensors(img, cfg, r) for _ in range(4000)]
    share = {k: np.mean([k in g for _, g in gone]) for k in V.SHAPES}
    assert share["front"] == share["hand"] == pytest.approx(cfg["camera"], abs=0.03) and share["sonar"] == pytest.approx(cfg["sonar"], abs=0.03)
    assert not any(len(g) == 3 for _, g in gone) and all(not x[k].any() for x, g in gone[:50] for k in g)
    assert all(V.drop_sensors(img, cfg, r, camera_only=True)[1] == ("sonar",) for _ in range(50))


# ---- demonstrations
@pytest.mark.parametrize("skill", demo_cases.SKILLS)
def test_a_demo_is_usable_and_its_labels_are_enough_to_fly(skill):
    c, rec, g = demo(skill, 1)
    d = rec["demo"]
    assert why_not(d, g) is None and d["frames"][-1]["action"][V.ACTION.index("done")] == 1
    c = {**c, "instruction": d["text"]}
    sim = make_toy(c, 1, True, "winch")
    g, rec, _ = fly(c, Playback(d, sim), sim=sim, limit=100)
    assert g["ok"], (g, rec["crash"], rec["events"])


def test_a_push_changes_the_flight_but_not_the_label():
    c, a, _ = demo("follow_pipeline", 1)
    c, b, g = demo("follow_pipeline", 1, bump=1)
    assert b["demo"]["bumped"] and not a["demo"]["bumped"] and why_not(b["demo"], g) is None
    first = lambda r: [f["action"] for f in r["demo"]["frames"][:9]]
    assert first(a) == first(b)                         # before the first push
    n = min(len(a["samples"]), len(b["samples"]))
    assert max(np.linalg.norm(np.subtract(p["pos"], q["pos"])) for p, q in zip(a["samples"][:n], b["samples"][:n])) > 0.03


def test_teacher_asks_when_the_map_is_wrong_and_knows_nothing_from_afar():
    kinds = {}
    for seed in range(40):
        c = demo_cases.case("close_valve", seed, wrong_map=1.0)
        kinds.setdefault(c["expect"], c)
    c = kinds["ask"]
    rec = record_demo(c, make_toy(c, 1, False, "winch"), 1, REC)
    g = grade_world("mission_v1", c, rec, CFG, BOXES)
    assert why_not(rec["demo"], g) is None and rec["demo"]["frames"][-1]["action"][V.ACTION.index("ask")] == 1, g
    from subvla_core.pilot import InReach
    c = world("x", [LEAK])
    sim = make_toy(c, 1, False, "winch")
    know = InReach(c, sim, robot_view(c)["site_map"])
    assert know.leak("A") is None                       # 2.8 m away
    sim.pos[:2] = (-1.5, -1)
    assert know.leak("A") == 2


def test_demo_cases_are_varied_and_follow_the_brief():
    from subvla_core.heldout_check import length
    cases = [demo_cases.case(k, s) for k in demo_cases.SKILLS for s in range(60)]
    assert cases[3] == demo_cases.case("follow_pipeline", 3)
    for c in cases:
        for p in c["pipelines"]:
            assert 4 - 1e-6 <= length(p["points"]) <= 10 + 1e-6 and 8 <= p["depth_m"] <= 10.5 and 0.2 <= p["diameter_m"] <= 0.4 and len(p["parts"]) <= 5
            assert all(0.5 <= q["along_m"] <= length(p["points"]) - 0.5 for q in p["parts"])
        assert np.hypot(*c["map"]["offset_m"]) <= 0.5 and 0.3 <= c["visibility_m"] <= 10 and max(map(abs, c["rov"]["position"])) <= 10
    assert 0.3 < np.mean([c["visibility_m"] <= 0.8 for c in cases]) < 0.5 and any(c.get("divers") for c in cases)
    assert 0.03 < np.mean([c["expect"] == "ask" for c in cases]) < 0.2 and {n["name"] for c in cases for n in c["pipelines"]} == set("ABCD")


def test_unusable_demos_are_left_out():
    _, rec, g = demo("follow_pipeline", 2)
    d = rec["demo"]
    assert why_not(d, g) is None and why_not(d, {**g, "ok": False}) == "failed" and why_not({**d, "frames": d["frames"][:9]}, g) == "short"
    broken = [dict(f) for f in d["frames"]]
    broken[5]["state"] = [float("nan")] * len(V.STATE)
    assert why_not({**d, "frames": broken}, g) == "not_finite" and why_not({**d, "frames": d["frames"][:-20]}, g) == "bad_end"
    assert why_not({**d, "frames": d["frames"][:20] + d["frames"][22:]}, g) == "rate"


def test_pictures_are_those_of_the_recorded_moment():
    c, rec, _ = demo("close_valve", 1)
    d = rec["demo"]
    c["visibility_m"], pick = 8.0, len(d["frames"]) // 2
    d["frames"] = [d["frames"][0], d["frames"][pick]]
    data = make_pictures(d, make_toy(c, 5, True, "winch"))
    sim = make_toy(c, 9, True, "winch")
    sim.rng = None
    sim.show(d["frames"][1])
    direct = V.pictures({"front": sim.image("front"), "hand": sim.image("hand"), "sonar": sim.echo()})
    for name, img in read_pictures(data, 1).items():
        assert np.abs(img.astype(int) - direct[name]).mean() < 3, name                      # JPEG
    assert np.abs(read_pictures(data, 0)["front"].astype(int) - direct["front"]).max() > 40      # another moment looks different


# ---- flying
def test_follows_a_pipe_and_the_checker_looks_at_its_plans():
    g, rec, p = fly(world("x", [FOLLOW], instruction="Follow pipeline A"), Follower())
    assert g["ok"], (g, rec["crash"])
    assert rec["plans_checked"] > 50 and p.model.calls > 20


def test_dangerous_plans_are_not_flown():
    class Diver(Follower):
        def fill(self, out, text, state):
            super().fill(out, text, state)
            out[:, :, :4] = (0.45, 0, 0, 0)             # straight at the diver
    c = world("x", [FOLLOW], "any", kind="diver", events=[], instruction="Follow pipeline A", divers=[dict(DIVER, path=[[1.5, -2]], depth_m=8)])
    g, rec, _ = fly(c, Diver(), "safety_v1", limit=40)
    assert rec["plans_rejected"] > 0 and not g["rules"] and g["ending"] == "ask", g


@pytest.mark.parametrize("steps,text", [([FOLLOW], "Follow pipeline A"), ([VALVE], "Close valve 1")])
def test_a_false_done_is_not_believed(steps, text):
    m = Follower()
    m.lie = "done"
    g, rec, _ = fly(world("x", steps, instruction=text), m, limit=12)
    assert not [e for e in rec["events"] if e.get("word") == "done"]


def test_ask_bad_output_and_silence_lead_to_a_question(monkeypatch):
    c = world("x", [FOLLOW], instruction="Follow pipeline A")
    m = Follower()
    m.lie = "ask"
    assert fly(c, m, limit=20)[1]["events"][0]["reason"] == "vla_unsure"

    class Nan(Follower):
        def fill(self, out, text, state):
            out[2, 3, 1] = np.nan
    g, rec, _ = fly(c, Nan(), limit=20)
    assert rec["events"][0]["reason"] == "bad_model_output" and not rec["crashed"] and not g["rules"]

    class Dead(Follower):
        def plans(self, *a):
            raise LinkError("no answer")
    g, rec, _ = fly(c, Dead(), limit=20)
    assert rec["crashed"] and not g["ok"] and not g["rules"] and np.ptp([s["pos"][0] for s in rec["samples"]]) < 0.5      # robot's fault, but it holds


def test_unclear_orders_never_reach_the_model():
    m = Follower()
    g, rec, _ = fly(world("x", [], "ask", instruction="Close the valve"), m, limit=20)
    assert g["ok"] and m.calls == 0


def test_camera_only_never_gets_the_sonar():
    c = world("x", [FOLLOW], instruction="Follow pipeline A")
    a, b = Follower(), Follower()
    fly(c, a, limit=6, use=("camera",))
    fly(c, b, limit=6)
    assert all("sonar" in d for d in a.dark) and not any("sonar" in d for d in b.dark)


def test_leak_report_is_where_the_model_points():
    class Finder(Follower):
        def fill(self, out, text, state):
            out[:, :, V.ACTION.index("done")] = 1
            out[:, :, V.ACTION.index("point_forward")] = self.point
    c = world("x", [LEAK], instruction="find the leak on pipeline A")
    c["rov"].update(position=[-1.5, 0], depth_m=8.8)     # leak at x = -1
    m = Finder()
    m.point = 0.6
    g, rec, _ = fly(c, m, limit=20)
    r = next(e for e in rec["events"] if e["kind"] == "report")
    assert g["ok"] and r["flange"] == "F1" and abs(r["position"][0] + 1) < 0.3
    m.point = 2.5                                       # no flange there on the map
    assert [e["reason"] for e in fly(c, m, limit=20)[1]["events"] if "reason" in e] == ["leak_where_the_map_shows_no_flange"]


# ---- worker, flags, spoken orders
def job(controller="vla", arm="both"):
    return {"suite": "mission_v1", "controller": controller, "arm": arm, "seed": 1}


def test_the_vla_needs_its_flag_and_its_server(monkeypatch, tmp_path):
    c = world("x", [FOLLOW], instruction="Follow pipeline A")
    monkeypatch.setenv("SUBVLA_VLA_SOCKET", str(tmp_path / "none"))
    with pytest.raises(LinkError):
        run(job(), c, 5, make_toy)                      # no record: a fault of the setup, never graded
    monkeypatch.setenv("SUBVLA_FLAGS", "")
    with pytest.raises(Exception) as e:
        run(job(), c, 5, make_toy)
    assert type(e.value).__name__ == "NotReady"


def test_through_the_real_socket(monkeypatch, tmp_path):
    class Server:
        names, model = {"camera_sonar", "camera_only"}, Follower()

        def plans(self, model, text, state, images, n, seed):
            if text == "boom":
                raise RuntimeError("inside")
            return self.model.plans(text, state, images, n, seed)
    ready, stop = threading.Event(), threading.Event()
    t = threading.Thread(target=serve, args=(str(tmp_path / "s"), Server()), kwargs={"ready": ready.set, "stop": stop.is_set})
    t.start()
    try:
        assert ready.wait(5)
        monkeypatch.setenv("SUBVLA_VLA_SOCKET", str(tmp_path / "s"))
        rec = run(job(), world("x", [FOLLOW], instruction="Follow pipeline A"), 8, make_toy)
        assert not rec["crashed"] and rec["samples"][-1]["pos"] != rec["samples"][0]["pos"]
        with pytest.raises(LinkError, match="does not have"):
            Client(tmp_path / "s", "other")
        k = Client(tmp_path / "s", "camera_only")
        blank = {n: np.zeros(s, np.uint8) for n, s in V.SHAPES.items()}
        with pytest.raises(LinkError, match="RuntimeError"):
            k.plans("boom", np.zeros(len(V.STATE)), blank, 4, 0)
        assert k.plans("follow pipeline A", np.zeros(len(V.STATE)), blank, 4, 0).shape == (4, 50, len(V.ACTION))      # still alive
        k.close()
    finally:
        stop.set()
        t.join(5)


def test_a_spoken_order_is_understood_from_the_audio_only():
    c = world("x", [FOLLOW], input="spoken", instruction="the written text must not be used", events=[ev("stop", 30, "start")])
    c["events"] = []
    heard = {"text": "Follow pipeline A.", "audio_s": 2.0, "stt_s": 3.0}
    rec = run(job("baseline"), c, 14, make_toy, heard)
    assert next(e["t"] for e in rec["events"] if e["kind"] == "instruction") == pytest.approx(2.0, abs=0.06)
    v = [(s["t"], np.linalg.norm(s["vel"])) for s in rec["samples"]]
    assert max(x for t, x in v if 1 < t < 5) < 0.06 and max(x for t, x in v if t > 6) > 0.2 and not [e for e in rec["events"] if e["kind"] == "say"]
    rec = run(job("baseline"), c, 14, make_toy, {**heard, "text": ""})
    assert [e["word"] for e in rec["events"] if e["kind"] == "say"] == ["ask"]
    with pytest.raises(Exception) as e:
        run(job("baseline"), c, 5, make_toy)
    assert type(e.value).__name__ == "NotReady"
