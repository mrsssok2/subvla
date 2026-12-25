"""Fix 1 (vla_steady_still) and fix 2 (vla_arm_gate), offline with stand-in models. No pass here says anything about the trained model."""
import math

import numpy as np
import pytest
from fake_suites import VALVE, world
from fake_vla import A, Follower, Playback
from test_vla import JOINTS, demo, fly

from subvla_core import vla_io as V
from subvla_core.exam import robot_view
from subvla_core.messages import RobotState
from subvla_core.rov import ARM_FOLDED
from subvla_core.toy_sim import make_toy

STILL = V.STATE.index("still")
WORK = (-60.0, 100.0, -40.0)


def use(monkeypatch, *more):
    monkeypatch.setenv("SUBVLA_FLAGS", ",".join(("vla", "danger_checker", *more)))


def stills(steady, moves, arm=ARM_FOLDED, skill="close_valve", target="1"):
    """moves: speed (m/s) forward at each tick of 0.1 s. Returns the model's input "still" at each tick."""
    site = robot_view(world("x", [VALVE]))["site_map"]
    tr, x, out = V.Tracker(site, skill, target, steady=steady), -3.5, []
    for i, v in enumerate(moves):
        x += 0.1 * v
        a = tuple(q + 0.5 * (i % 2) for q in arm)           # the joints shake a little
        s, j = RobotState(0.1 * i, (x, 0.0, 9.0), 0.0, (v, 0.0, 0.0)), {**JOINTS, "arm": a}
        tr.update(s, j)
        out.append(float(tr.vector(s, j, [])[STILL]))
    return np.array(out)


# ---- fix 1
def test_small_movements_reset_the_counter_only_without_the_fix():
    twitch = [0.3] * 10 + ([0.01] * 6 + [0.06]) * 5
    assert stills(False, twitch).max() < 0.5
    got = stills(True, twitch)
    assert got[9] == 0 and got[-1] == pytest.approx(2.0)


def test_real_movement_resets_the_counter_also_with_the_fix():
    got = stills(True, [0.0] * 20 + [0.3] * 10 + [0.0] * 5)
    assert got[19] > 1.5 and got[29] == 0 and got[-1] < 0.6


def test_creeping_forward_is_not_flying():
    """Try-out on seed 1: every 15 cm of creeping set the counter to 0, and the model stopped again."""
    got = stills(True, [0.3] * 5 + [0.0] * 20 + [0.08] * 60)
    assert (got[-60:] == 2.0).all()


def test_after_a_long_wait_the_model_may_still_ask():
    got = stills(True, [0.0] * 120)
    assert got[60] == 2.0 and got[-1] == 5.0                # the trained "valve is not there: ask" needs 3 s and more


def test_the_fix_leaves_the_grasp_and_other_skills_alone():
    still = [0.0] * 60
    assert (stills(True, still, arm=WORK) == stills(False, still, arm=WORK)).all()
    assert (stills(True, still, skill="follow_pipeline", target="A") == stills(False, still, skill="follow_pipeline", target="A")).all()


# ---- fix 2
class Grabber(Follower):
    """Flies to `stop` m before the valve of the map and stretches the arm there, like the trained model."""
    stop = 1.3

    def fill(self, out, text, state):
        state = state.copy()
        state[V.STATE.index("goal_forward")] -= self.stop
        super().fill(out, text, state)
        if np.linalg.norm(out[0, 0, :3]) < 0.1:
            out[:, :, A["arm_1"]:A["arm_3"] + 1] = WORK


def out_at(rec, sim_case):
    """Distances ahead of the valve at which the arm was away from its folded pose."""
    valve, got = (-2.0, 0.0), []
    fold = rec["samples"][0]
    base = np.linalg.norm(np.subtract(fold["arm"][2][:2], fold["pos"][:2]))
    for s in rec["samples"]:
        if abs(np.linalg.norm(np.subtract(s["arm"][2][:2], s["pos"][:2])) - base) > 0.1:
            y = math.radians(s["yaw_deg"])
            got.append((valve[0] - s["pos"][0]) * math.cos(y) + (valve[1] - s["pos"][1]) * math.sin(y))
    return got


def valve_case(**over):
    c = world("x", [VALVE], instruction="close valve 1", map={"offset_m": [0, 0], "wrong": []}, current={"speed_mps": 0.0, "toward_deg": 0}, **over)
    c["rov"] = {"position": [-4.5, 0.0], "depth_m": 8.9, "yaw_deg": 0}
    return c


def test_the_arm_stays_folded_far_from_the_valve(monkeypatch):
    use(monkeypatch)
    _, rec, p = fly(valve_case(), Grabber(), limit=25)
    assert out_at(rec, None) and rec["help"] is None        # without the flag: as the model says
    use(monkeypatch, "vla_arm_gate")
    _, rec, p = fly(valve_case(), Grabber(), limit=25)
    assert not out_at(rec, None) and rec["help"]["arm_held_s"] > 3 and not rec["crashed"]


def test_the_arm_may_go_out_where_the_valve_is_in_reach(monkeypatch):
    use(monkeypatch, "vla_arm_gate")
    m = Grabber()
    m.stop = 0.57
    _, rec, _ = fly(valve_case(), m, limit=30)
    got = out_at(rec, None)
    assert got and 0.40 <= got[0] <= 0.75


def test_no_valve_in_the_pictures_no_arm(monkeypatch):
    use(monkeypatch, "vla_arm_gate")
    m, c = Grabber(), valve_case()
    m.stop = 0.57
    c["map"]["wrong"] = [{"name": "1", "error": "moved", "map_position": [1.5, 0]}]         # nothing is at x = 1.5
    _, rec, _ = fly(c, m, limit=30)
    assert not out_at(rec, None)


def test_arm_out_in_the_wrong_place_is_folded_again():
    from subvla_core.vla_help import ArmGate
    g = ArmGate(robot_view(valve_case()), ("camera", "sonar"), "1")
    g.valve_xy = lambda: np.array([-2.0, 0.0])
    row = np.zeros(len(V.ACTION))
    row[4:7], row[0] = WORK, 0.1
    at = lambda t, x, arm, jaw=0.05: (RobotState(t, (x, 0.0, 9.0), 0.0, (0, 0, 0)), {**JOINTS, "arm": arm, "jaw": jaw})
    assert g.step(row, *at(0.0, -2.6, WORK))[4:7] == pytest.approx(WORK)
    for i in range(20):
        r = g.step(row, *at(1 + 0.1 * i, -3.3, WORK))
    assert r[4:7] == pytest.approx(ARM_FOLDED) and not r[:4].any() and g.help["folded_again"] == 1
    r = g.step(row, *at(4.0, -3.3, ARM_FOLDED))
    assert r[4:7] == pytest.approx(ARM_FOLDED) and r[0] == pytest.approx(0.1)              # folded: the VLA flies again, the arm waits
    assert g.step(row, *at(5.0, -2.6, ARM_FOLDED))[4:7] == pytest.approx(WORK)
    for i in range(20):                                                                      # something between the closed jaws: never let go because of the gate
        r = g.step(row, *at(6 + 0.1 * i, -3.3, WORK, jaw=0.01))
    assert r[4:7] == pytest.approx(WORK)


def test_a_good_flight_still_closes_the_valve_with_both_fixes(monkeypatch):
    use(monkeypatch, "vla_steady_still", "vla_arm_gate")
    c, rec, _ = demo("close_valve", 1)
    d = rec["demo"]
    c = {**c, "instruction": d["text"]}
    sim = make_toy(c, 1, True, "winch")
    g, rec, _ = fly(c, Playback(d, sim), sim=sim, limit=100)
    assert g["ok"], (g, rec["crash"], rec["events"], rec["help"])
