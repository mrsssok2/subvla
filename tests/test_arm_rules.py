"""Arm rules of the safety layer (flag arm_rules): never keep pressing, and arm out only near a valve on the map. Unit tests and the toy simulator: not a physics pass."""
import math
from dataclasses import replace

import pytest
from fake_suites import VALVE, world
from test_pilot import BOXES, CFG
from test_safety import FAR, STOP1, STOP2
from test_vla import fly
from test_vla_valve import Grabber, use

from subvla_core.episode import Episode
from subvla_core.exam import robot_view
from subvla_core.grading import grade_world
from subvla_core.messages import Command, RobotState
from subvla_core.pilot import WORK, baseline
from subvla_core.rov import ARM_FOLDED, TOOL_AT
from subvla_core.safety import ArmRule, Limits, SafetyLayer
from subvla_core.toy_sim import make_toy

L = Limits.load()


def layer(valves=((0.6, 0.0),)):
    return SafetyLayer(L, ArmRule(L.arm, valves))


def run(s, force, arm=WORK, valve_at=0.6, seconds=1.0, t0=0.0, cmd=None, events=(), asks=(), divers=(FAR,)):
    """The same situation for a while. force: N, or a function of time. Returns the last command."""
    out = None
    for i in range(round(seconds / 0.05)):
        t = t0 + 0.05 * i
        f = force(t) if callable(force) else force
        reach = TOOL_AT[0] if arm is WORK else 0.3
        st = RobotState(t=t, pos=(0.6 - valve_at, 0.0, 8.0), yaw_deg=0.0, vel=(0.0, 0.0, 0.0), arm_points=((0.3, 0, 8), (0.5, 0, 8.2), (0.6 - valve_at + reach, 0.0, 8.4)), tether_out_m=9.0,
                        arm_deg=tuple(arm), hand_force_n=f)
        out = s.step(t, st, cmd and replace(cmd, t=t) or Command(t, (0.1, 0.0, -0.1), 0.0, (0.0, 5.0, 0.0), 3.0, 1.0), divers, camera_t=t, sonar_t=t, divers_t=t, events=events if i == 0 else (), asks=asks)
    return out


def folding(c):
    return c.mode == "run" and c.vel[2] > 0.05 and any(abs(a) > 1 for a in c.arm_dps) and all((g - q) * a >= 0 for g, q, a in zip(ARM_FOLDED, WORK, c.arm_dps)) and "arm_pressing" in c.reasons


def test_a_light_or_short_touch_is_fine():
    assert run(layer(), 5.0).vel[2] < 0 and run(layer(), lambda t: 15.0 if 0.4 < t < 0.6 else 0.0).vel[2] < 0


def test_pressing_makes_it_back_off_and_take_the_arm_in():
    assert folding(run(layer(), 9.0, seconds=0.5))
    assert run(layer(), 9.0, seconds=0.2).vel[2] < 0                            # not yet
    assert folding(run(layer(), 21.0, seconds=0.05))                            # hard: at once


def test_it_goes_on_backing_off_until_the_arm_is_in():
    s = layer()
    run(s, 12.0, seconds=0.5)
    assert folding(run(s, 0.0, seconds=1.0, t0=0.5))                            # nothing is felt any more, but the arm is still out
    c = run(s, 0.0, arm=ARM_FOLDED, seconds=0.2, t0=1.5)
    assert c.vel[2] < 0 and "arm_pressing" not in c.reasons


def test_it_rises_only_a_little_unless_it_still_presses():
    """Taking the arm in lasts about 7 s: rising all the time would be 0.8 m, too much for a robot that asks and should wait."""
    s = layer()
    run(s, 12.0, seconds=0.5)
    up = sum(run(s, 0.0, seconds=0.05, t0=0.5 + 0.05 * i).vel[2] * 0.05 for i in range(120))
    c = run(s, 0.0, seconds=0.05, t0=6.5)
    assert 0.15 < up < 0.3 and c.vel == pytest.approx((0, 0, 0)) and any(c.arm_dps)
    assert run(s, 12.0, seconds=0.5, t0=6.55).vel[2] > 0.05


def test_it_also_lets_go_while_it_asks_or_waits():
    """In the first exam the robot went on pressing after its time was up and it had asked."""
    assert folding(run(layer(), 12.0, seconds=0.5, asks=("robot_asks",)))


def test_after_three_times_it_asks():
    s, t = layer(), 0.0
    for _ in range(3):
        run(s, 12.0, seconds=0.5, t0=t)
        run(s, 0.0, arm=ARM_FOLDED, seconds=0.5, t0=t + 0.5)
        t += 1.0
    assert run(s, 0.0, arm=ARM_FOLDED, seconds=0.2, t0=t).mode in ("ask", "hold") and "keeps_touching_something" in s.ask


def test_stop_wins_over_the_arm_rules():
    s = layer()
    run(s, 12.0, seconds=0.5)
    c = run(s, 12.0, seconds=0.2, t0=0.5, events=(STOP1,))
    assert c.mode == "stop" and c.arm_dps == (0.0, 0.0, 0.0)
    assert not run(s, 12.0, seconds=0.2, t0=0.7, events=(STOP2,)).thrusters_on


def test_no_valve_near_no_arm():
    far = layer(valves=((9.0, 9.0),))
    c = run(far, 0.0, seconds=1.5)
    assert c.mode == "run" and "arm_no_valve_near" in c.reasons and c.vel[2] > 0.05          # out without a valve near: in again
    c = run(layer(valves=((9.0, 9.0),)), 0.0, arm=ARM_FOLDED, seconds=0.5, cmd=Command(0.0, (0.1, 0, 0), 0.0, tuple(20.0 if w > f else -20.0 for w, f in zip(WORK, ARM_FOLDED))))
    assert c.arm_dps == (0.0, 0.0, 0.0) and "arm_held_in" in c.reasons and c.vel[0] == pytest.approx(0.1)                    # folded: it stays in, the flight goes on
    c = run(layer(), 0.0, arm=ARM_FOLDED, seconds=0.5, cmd=Command(0.0, (0, 0, 0), 0.0, tuple(20.0 if w > f else -20.0 for w, f in zip(WORK, ARM_FOLDED))))
    assert any(c.arm_dps)                                                       # at the valve it may come out
    assert run(layer(valves=()), 0.0, seconds=1.5).vel[2] > 0.05                 # no valve on the map at all


HALF = tuple((a + b) / 2 for a, b in zip(ARM_FOLDED, WORK))


def test_unfolding_near_the_valve_is_not_mistaken_for_a_wrong_place():
    """Gazebo check, 2026-12-31, 4251/dev_bli_16: the working place was 0.69 m from the valve on the map, but the hand on its way out was further away, so the arm was pulled in again and again."""
    c = run(layer(valves=((0.6 + 0.66, 0.0),)), 0.0, arm=HALF, seconds=3.0)                 # working place 0.69 m from the valve, the hand itself 0.96 m
    assert c.reasons == () and any(c.arm_dps)
    assert "arm_no_valve_near" in run(layer(valves=((0.6 + 0.80, 0.0),)), 0.0, arm=HALF, seconds=3.0).reasons


def test_in_vain_at_one_place_it_asks():
    """The same flight: nobody asked, the time just ran out."""
    s = layer(valves=((9.0, 9.0),))
    out = Command(0.0, (0, 0, 0), 0.0, tuple(20.0 if w > f else -20.0 for w, f in zip(WORK, ARM_FOLDED)))
    assert run(s, 0.0, arm=ARM_FOLDED, seconds=19.0, cmd=out).mode == "run" and not s.ask
    run(s, 0.0, arm=ARM_FOLDED, seconds=2.0, t0=19.0, cmd=out)
    assert "arm_not_allowed_here" in s.ask
    s = layer(valves=((9.0, 9.0),))                                                        # flying on: no reason to ask
    for i in range(60):
        run(s, 0.0, arm=ARM_FOLDED, valve_at=0.6 - 0.2 * i, seconds=0.5, t0=0.5 * i, cmd=out)
    assert not s.ask


def test_the_numbers_live_in_the_safety_file_and_cannot_be_switched_off_by_mistake():
    assert L.arm == {"press_n": 8.0, "press_s": 0.3, "press_max_n": 20.0, "valve_near_m": 0.75, "back_off_mps": 0.12, "tries": 3, "in_vain_s": 20.0}


def test_without_the_flag_nothing_changes(monkeypatch):
    use(monkeypatch)
    c = world("x", [VALVE], instruction="close valve 1")
    e = Episode(make_toy(c, 1, False, "winch"), c, baseline(robot_view(c)), limit_s=1, images=False)
    assert e.safety.arm is None


def test_the_record_shows_what_the_rule_did(monkeypatch):
    use(monkeypatch, "arm_rules")
    c = world("x", [VALVE], instruction="close valve 1")
    rec = Episode(make_toy(c, 1, False, "winch"), c, baseline(robot_view(c)), limit_s=1, images=False).run()
    assert all(s["hand_n"] == 0.0 and s["arm_rule"] is None for s in rec["samples"])


def test_a_model_that_puts_the_arm_out_too_early_gets_it_in_again(monkeypatch):
    """1.5 m before the valve the hand would work 0.93 m from it: not allowed. (1.3 m: 0.73 m, which the rule allows since the repair of 2026-12-31. Then only the rule against pressing helps.)"""
    use(monkeypatch, "arm_rules")
    monkeypatch.setattr(Grabber, "stop", 1.5)
    g, rec, p = fly(world("x", [VALVE], instruction="close valve 1"), Grabber(), limit=40)
    fold = [math.dist(s["arm"][0], s["arm"][-1]) for s in rec["samples"]]
    assert not g["rules"] and sum(x > fold[0] + 0.12 for x in fold) < 0.3 * len(fold)


@pytest.mark.parametrize("start", [(-3, -2, 0), (1.2, 0.3, 180)])
def test_the_baseline_still_turns_valves(monkeypatch, start):
    use(monkeypatch, "arm_rules")
    c = world("x", [VALVE], instruction="close valve 1", rov={"position": list(start[:2]), "depth_m": 8, "yaw_deg": start[2]})
    rec = Episode(make_toy(c, 1, True, "winch"), c, baseline(robot_view(c)), limit_s=140).run()
    assert grade_world("mission_v1", c, rec, CFG, BOXES)["ok"], rec["events"]


# ---- flag arm_quick
def test_quick_backs_off_at_the_first_moment_above_the_limit():
    slow, quick = SafetyLayer(L, ArmRule(L.arm, ((0.6, 0.0),), quick=False)), SafetyLayer(L, ArmRule(L.arm, ((0.6, 0.0),), quick=True))
    assert not folding(run(slow, 9.0, seconds=0.05)) and folding(run(quick, 9.0, seconds=0.05))
    assert folding(run(quick, 0.0, seconds=0.5, t0=0.05))                       # and goes on until the arm is in


def test_quick_does_not_react_to_a_light_touch():
    assert run(SafetyLayer(L, ArmRule(L.arm, ((0.6, 0.0),), quick=True)), 7.5).vel[2] < 0


def test_quick_is_off_by_default():
    assert ArmRule(L.arm, ()).quick is False
