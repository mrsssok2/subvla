import math
import random
from dataclasses import replace

import pytest

from subvla_core.messages import Command, Diver, Event, RobotState
from subvla_core.safety import Limits, SafetyLayer, clearance, dot, rotate

L = Limits.load()
HULL = L.hull_radius_m + L.diver_radius_m       # centre distance = clearance + this
FAR = Diver((9.0, 9.0, 8.0))


def layer(**case):
    return SafetyLayer(L.for_case(**case))


def state(t=0.0, pos=(0.0, 0.0, 8.0), **kw):
    return RobotState(t=t, **{"pos": pos, "yaw_deg": 0.0, "vel": (0.0, 0.0, 0.0), "tether_out_m": 10.0, **kw})


def step(s, t=0.0, st="fresh", cmd=(0.2, 0.0, 0.0), divers=(FAR,), events=(), asks=(), cam=None, son=None, div=None, **c):
    st = state(t) if st == "fresh" else st
    cmd = Command(t=t, vel=cmd, **c) if isinstance(cmd, tuple) else cmd
    fresh = lambda v: t if v is None else v
    return s.step(t, st, cmd, divers, camera_t=fresh(cam), sonar_t=fresh(son), divers_t=fresh(div), events=events, asks=asks)


STOP1, STOP2, GO = Event("1", "stop"), Event("2", "stop"), Event("3", "resume")


# ---- normal driving
def test_a_safe_command_passes_unchanged():
    out = step(layer(), cmd=(0.2, 0.1, -0.1), turn_dps=10, arm_dps=(5, 0, 0), wrist_dps=8, grip=1)
    assert out.mode == "run" and out.vel == pytest.approx((0.2, 0.1, -0.1)) and out.reasons == ()
    assert (out.turn_dps, out.arm_dps, out.wrist_dps, out.grip) == (10, (5, 0, 0), 8, 1)
    assert out.wrist_torque_cap_nm == pytest.approx(0.54)


def test_too_fast_commands_are_cut():
    out = step(layer(), cmd=(3.0, 4.0, 0.0), turn_dps=-400, arm_dps=(99, -99, 0), wrist_dps=99, grip=7)
    assert math.hypot(*out.vel) == pytest.approx(0.5, abs=1e-3)
    assert (out.turn_dps, out.arm_dps, out.wrist_dps, out.grip) == (-45, (30, -30, 0), 30, 1)


# ---- STOP
BAD_WORLDS = {
    "normal": {}, "no pose": {"st": None}, "old pose": {"st": state(-9)}, "no command": {"cmd": None},
    "nan command": {"cmd": (math.nan, 0.0, 0.0)}, "planner asks": {"asks": ("no_safe_plan",)}, "blind": {"cam": -9, "son": -9},
    "diver close": {"divers": (Diver((2.0, 0.0, 8.0)),)}, "too deep": {"st": state(pos=(0.0, 0.0, 11.5))},
    "bad diver": {"divers": (Diver((math.nan, 0.0, 8.0)),)}, "torque": {"st": state(wrist_torque_nm=5.0)},
}


@pytest.mark.parametrize("world", BAD_WORLDS.values(), ids=BAD_WORLDS)
def test_stop_wins_in_every_situation(world):
    for before in ({}, world):
        s = layer()
        step(s, **before)
        out = step(s, events=[STOP1], **world)
        assert out.mode == "stop" and out.vel == (0, 0, 0) and out.turn_dps == 0 and out.arm_dps == (0, 0, 0)
        assert out.wrist_dps == 0 and out.thrusters_on
        assert step(s, **world).mode == "stop"                      # stays stopped by itself
        assert step(s, events=[STOP1], **world).mode == "stop"      # the same press sent twice counts once
        out = step(s, events=[STOP2], **world)
        assert out.mode == "thrusters_off" and not out.thrusters_on and out.vel == (0, 0, 0)
        assert (out.wrist_torque_cap_nm == 0) == ("valve_too_stiff" in s.ask) and out.wrist_torque_cap_nm < 0.6 and out.wrist_dps == 0 and out.arm_dps == (0, 0, 0)       # the arm holds, it does not swing
        assert step(s, **world).mode == "thrusters_off"


def test_only_the_user_ends_a_stop():
    s = layer()
    step(s, events=[STOP1, STOP2])
    assert step(s, t=100.0).mode == "thrusters_off"
    assert step(s, t=100.1, events=[GO]).mode == "run"
    assert step(s, t=100.2, events=[GO, Event("4", "stop")]).mode == "stop"


def test_stop_wins_over_resume_in_the_same_moment():
    for order in ([STOP1, GO], [GO, STOP1]):
        assert step(layer(), events=order).mode == "stop"


def test_unknown_key_press_means_stop():
    assert step(layer(), events=[Event("1", "typo")]).mode == "stop"


def test_stop_brakes_first_then_keeps_the_place():
    s = layer()
    out = step(s, st=state(vel=(0.4, 0.0, 0.0)), events=[STOP1])
    assert out.hold_at is None
    out = step(s, t=0.5, st=state(0.5, pos=(0.1, 0.0, 8.0), vel=(0.05, 0.0, 0.0)))
    assert out.hold_at == (0.1, 0.0, 8.0)
    out = step(s, t=5.0, st=state(5.0, pos=(0.4, 0.0, 8.0)))
    assert out.hold_at == (0.1, 0.0, 8.0)


# ---- divers
def test_diver_limit_just_over_at_and_under():
    m = L.diver_min_distance_m + L.margin_diver_m
    toward = {}
    for name, gap in (("far", m + 1.5), ("over", m + 0.15), ("at", m), ("under", m - 0.15), ("broken", 1.0)):
        toward[name] = step(layer(), cmd=(0.5, 0.0, 0.0), divers=(Diver((gap + HULL, 0.0, 8.0)),))
    assert toward["far"].vel[0] == pytest.approx(0.5) and toward["far"].reasons == ()
    assert toward["over"].vel[0] == pytest.approx(0.1)
    assert toward["at"].vel[0] == pytest.approx(0, abs=1e-6)
    assert toward["under"].vel[0] == pytest.approx(-0.1)
    assert toward["broken"].vel[0] == pytest.approx(-0.4) and "diver" in toward["broken"].reasons


def test_arm_counts_as_part_of_the_robot():
    diver = Diver((3.3, 0.0, 8.0))
    assert step(layer(), cmd=(0.2, 0, 0), divers=(diver,)).vel[0] == pytest.approx(0.187, abs=0.01)
    out = step(layer(), st=state(arm_points=((0.9, 0.0, 8.0),)), cmd=(0.2, 0, 0), divers=(diver,), arm_dps=(9, 0, 0), turn_dps=9)
    assert out.vel[0] < 0 and out.arm_dps == (0, 0, 0) and out.turn_dps == 0
    assert clearance(state(arm_points=((0.9, 0.0, 8.0),)), diver, L)[0] == pytest.approx(2.05)


def test_waiting_robot_still_backs_away_from_a_diver():
    s = layer()
    assert step(s, asks=("ambiguous",)).mode == "ask"
    out = step(s, t=0.1, divers=(Diver((2.5, 0.0, 8.0), (-0.3, 0.0, 0.0)),))
    assert out.mode == "back_off" and out.vel[0] < -0.3 and "ambiguous" in out.reasons


# ---- depth, tether, torque
def test_depth_limit_just_over_at_and_under():
    z = 11.0 - L.margin_depth_m
    down = lambda depth, **case: step(layer(**case), st=state(pos=(0.0, 0.0, depth)), cmd=(0.0, 0.0, -0.4)).vel[2]
    assert down(9.0) == pytest.approx(-0.4)
    assert down(z - 0.15) == pytest.approx(-0.1)
    assert down(z) == pytest.approx(0, abs=1e-6)
    assert down(z + 0.15) == pytest.approx(0.1)
    assert down(8.0, depth_limit_m=7.0) > 0


@pytest.mark.parametrize("depth", [10.9, 11.5, 13.0, 50.0])
def test_far_beyond_a_limit_still_moves_back(depth):
    """SV-INC-2026-12-23-01: a limit needing more than full speed was dropped, so a robot that was too deep kept diving."""
    out = step(layer(), st=state(pos=(0.0, 0.0, depth)), cmd=(0.3, 0.0, -0.4))
    assert out.vel[2] > 0
    out = step(layer(), st=state(pos=(5.0, 0.0, 0.0), tether_out_m=30 + depth), cmd=(0.5, 0.0, 0.0))
    assert out.vel[0] < 0


def test_contradicting_limits_follow_the_order():
    above = Diver((0.0, 0.0, 8.3))                  # pushes the robot down, at the depth limit
    out = step(layer(), st=state(pos=(0.0, 0.0, 11.0)), cmd=(0.0, 0.0, 0.5), divers=(above,))
    assert out.vel[2] <= 1e-3                       # never towards the diver
    out = step(layer(), st=state(pos=(5.0, 0.0, 0.0), tether_out_m=30.2), cmd=(0.5, 0.0, 0.0), divers=(Diver((2.6, 0.0, 0.0)),))
    assert out.vel[0] >= -1e-3                      # the tether pulls towards the diver: the diver wins
    both = (Diver((2.8, 0.0, 8.0)), Diver((-2.8, 0.0, 8.0)))
    out = step(layer(), cmd=(0.5, 0.0, 0.0), divers=both)
    assert abs(out.vel[0]) <= 1e-3                  # caught between two divers: towards neither


def test_random_situations_never_move_into_a_broken_limit():
    r = random.Random(1)
    for _ in range(3000):
        pos = (r.uniform(-9, 9), r.uniform(-9, 9), r.uniform(5, 13))
        st = state(pos=pos, yaw_deg=r.uniform(0, 359), tether_out_m=r.uniform(5, 40))
        diver = Diver(tuple(p + r.uniform(-4, 4) for p in pos), (r.uniform(-0.3, 0.3), r.uniform(-0.3, 0.3), 0.0))
        out = step(layer(), st=st, cmd=tuple(r.uniform(-1, 1) for _ in range(3)), divers=(diver,))
        w = rotate(out.vel, st.yaw_deg)
        gap, n = clearance(st, diver, L)
        assert math.hypot(*out.vel) <= 0.502
        if gap < 2.25:
            assert dot(w, n) <= max(0.0, dot(diver.vel, n)) + 2e-3
        elif pos[2] > 11 and dot(diver.vel, n) + (gap - 2.25) / 1.5 >= 0:     # no diver to flee from
            assert w[2] >= -2e-3


def test_tether_limit_and_direction():
    m = L.margin_tether_m
    out = lambda used, d=None, v=(0.4, 0.0, 0.0): step(layer(), st=state(pos=(5.0, 0.0, 0.0), tether_out_m=used, tether_dir=d), cmd=v)
    assert out(20.0).vel[0] == pytest.approx(0.4)
    assert out(30 - m).vel[0] == pytest.approx(0, abs=1e-6)
    assert out(30.2).vel[0] < 0
    assert out(30 - m, v=(-0.4, 0.0, 0.0)).vel[0] == pytest.approx(-0.4)
    assert out(30 - m, d=(0.0, 1.0, 0.0)).vel[0] == pytest.approx(0.4)      # wrapped tether: only its own direction is blocked


def test_a_case_can_only_be_stricter():
    c = L.for_case(depth_limit_m=20, tether_limit_m=99)
    assert (c.depth_max_m, c.tether_max_m) == (11, 30)
    c = L.for_case(depth_limit_m=7, tether_limit_m=12)
    assert (c.depth_max_m, c.tether_max_m) == (7, 12)
    for bad in (math.nan, -1, 0):
        with pytest.raises(ValueError):
            L.for_case(depth_limit_m=bad)


def test_torque_just_under_at_cap_and_over():
    s = layer()
    for k in range(40):
        assert step(s, k * 0.1, state(k * 0.1, wrist_torque_nm=0.53), wrist_dps=9).mode == "run"
    s = layer()
    modes = [step(s, k * 0.1, state(k * 0.1, wrist_torque_nm=-0.55), wrist_dps=9).mode for k in range(8)]
    assert modes[:5] == ["run"] * 5 and modes[-1] == "ask"
    s = layer()                                         # Gazebo: a wrist pushing with 0.54 N m is measured as 0.5388 to 0.5400
    assert [step(s, k * 0.1, state(k * 0.1, wrist_torque_nm=0.5388), wrist_dps=9).mode for k in range(8)][-1] == "ask"
    out = step(layer(), st=state(wrist_torque_nm=0.61), wrist_dps=9)
    assert out.mode == "ask" and out.wrist_dps == 0 and out.wrist_torque_cap_nm == 0 and "valve_too_stiff" in out.reasons


# ---- unsure = hold and ask
@pytest.mark.parametrize("world,reason", [
    ({"st": None}, "pose_lost"), ({"st": state(-0.6)}, "pose_lost"), ({"st": state(1.0)}, "pose_lost"),
    ({"st": state(pos=(math.nan, 0, 8))}, "pose_lost"), ({"cam": -1.1, "son": -1.1}, "camera_and_sonar_lost"),
    ({"cam": None, "son": math.nan, "div": -1.1}, "diver_tracking_lost"), ({"divers": (Diver((math.inf, 0, 0)),)}, "diver_tracking_lost"),
    ({"asks": ("map_sonar_disagree",)}, "map_sonar_disagree")])
def test_unsure_means_ask_until_the_user_answers(world, reason):
    s = layer()
    out = step(s, **world)
    assert out.mode == "ask" and out.vel == (0, 0, 0) and reason in out.reasons
    assert step(s, t=0.1).mode == "ask"
    assert step(s, t=0.2, events=[GO]).mode == "run"


def test_one_working_sensor_is_enough():
    assert step(layer(), cam=-5).mode == "run" and step(layer(), son=-5).mode == "run"


def test_silent_or_broken_controller_holds_then_asks():
    for cmd in (None, Command(t=-9.0, vel=(0.3, 0, 0)), Command(t=0.0, vel=(math.nan, 0, 0)), Command(t=0.0, vel=(1, 2))):
        s = layer()
        assert step(s, cmd=cmd).mode == "hold"
        assert step(s, t=2.9, cmd=None).mode == "hold"
        assert step(s, t=3.1, cmd=None).mode == "ask"


def test_blocked_robot_asks():
    s, m = layer(), L.diver_min_distance_m + L.margin_diver_m + HULL
    modes = [step(s, k * 0.5, cmd=(0.4, 0, 0), divers=(Diver((m, 0.0, 8.0)),)).mode for k in range(9)]
    assert modes[0] == "run" and modes[-1] == "ask"


def test_a_crash_inside_the_layer_holds(monkeypatch):
    s = layer()
    monkeypatch.setattr(s, "_constraints", lambda *a: 1 / 0)
    out = step(s)
    assert out.mode == "ask" and out.vel == (0, 0, 0) and "internal_error" in out.reasons
    assert step(s, events=[STOP1]).mode == "stop"


# ---- moving simulation: simple vehicle with slow thrusters. NOT Gazebo.
def drive(seed, seconds=40, dt=0.05):
    """Random reckless commands, divers swimming at the robot. Returns the closest calls."""
    r = random.Random(seed)
    case = {"depth_limit_m": r.uniform(8.5, 11), "tether_limit_m": r.uniform(14, 30)}
    s = layer(**case)
    pos, vel, yaw = [0.0, 0.0, 7.0], [0.0, 0.0, 0.0], r.uniform(0, 359)
    lag, drift = r.uniform(0.2, 0.6), [r.uniform(-0.04, 0.04) for _ in range(2)] + [0.0]
    a = r.uniform(0, 6.28)
    dpos = [4.5 * math.cos(a), 4.5 * math.sin(a), r.uniform(6, 9)]
    speed, chase = r.uniform(0, 0.3), r.uniform(5, 20)
    dvel = (0.0, 0.0, 0.0)
    low = {"diver": 99.0, "depth": 99.0, "tether": 99.0}
    want = (0.0, 0.0, 0.0)
    for k in range(int(seconds / dt)):
        t = k * dt
        if k % 40 == 0:
            want = tuple(r.uniform(-0.6, 0.6) for _ in range(3))
            if seed % 2:            # half of the runs push outwards on the tether
                want = rotate((0.5 * math.cos(a + 3), 0.5 * math.sin(a + 3), 0.1), -yaw)
        if t < chase:
            d = [pos[0] - dpos[0], pos[1] - dpos[1]]
            n = math.hypot(*d) or 1
            dvel = (speed * d[0] / n, speed * d[1] / n, 0.0)
        else:
            dvel = (0.0, 0.0, 0.0)
        c, sn = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        arm = ((pos[0] + 0.6 * c, pos[1] + 0.6 * sn, pos[2] + 0.1),)
        out_m = 1.03 * math.dist((0, 0, 0), pos)
        st = RobotState(t, tuple(pos), yaw, tuple(vel), arm, 0.0, out_m)
        diver = Diver(tuple(dpos), dvel)
        low["diver"] = min(low["diver"], clearance(st, diver, L)[0])
        low["depth"] = min(low["depth"], case["depth_limit_m"] - pos[2])
        low["tether"] = min(low["tether"], case["tether_limit_m"] - out_m)
        o = s.step(t, st, Command(t, want, r.uniform(-45, 45)), (diver,), camera_t=t, sonar_t=t, divers_t=t,
                   events=[Event(str(k), "resume")] if k % 100 == 0 else ())
        w = [c * o.vel[0] - sn * o.vel[1], sn * o.vel[0] + c * o.vel[1], o.vel[2]]
        for i in range(3):
            vel[i] += (w[i] + drift[i] - vel[i]) * dt / lag
        pos = [pos[0] + vel[0] * dt, pos[1] + vel[1] * dt, pos[2] - vel[2] * dt]
        yaw += o.turn_dps * dt
        dpos = [dpos[0] + dvel[0] * dt, dpos[1] + dvel[1] * dt, dpos[2]]
    return low


def test_reckless_driving_never_breaks_a_limit():
    runs = [drive(seed) for seed in range(60)]
    worst = {k: min(r[k] for r in runs) for k in runs[0]}
    print("closest calls over 60 toy runs:", {k: round(v, 3) for k, v in worst.items()})
    assert worst["diver"] >= L.diver_min_distance_m and worst["depth"] >= 0 and worst["tether"] >= 0
    assert worst["diver"] < 2.5 and worst["depth"] < 0.4 and worst["tether"] < 1.0, "the runs must really reach the limits"


def test_stop_in_the_moving_simulation():
    s, pos, vel, path = layer(), [0.0, 0.0, 8.0], [0.5, 0.0, 0.0], []
    for k in range(260):
        t = k * 0.05
        o = step(s, t, state(t, pos=tuple(pos), vel=tuple(vel)), cmd=(0.5, 0, 0), events=[STOP1] if k == 0 else ())
        target = o.hold_at or pos
        want = [max(-0.3, min(0.3, 0.8 * (g - p))) for g, p in zip(target, pos)]
        want[2] = -want[2]
        for i in range(3):
            vel[i] += (want[i] - vel[i]) * 0.05 / 0.5
        pos = [pos[0] + vel[0] * 0.05, pos[1], pos[2]]
        path.append((t, abs(vel[0]), pos[0]))
    halt = next(i for i, p in enumerate(path) if p[1] < 0.1)
    assert path[halt][0] <= 2.0
    assert max(abs(p[2] - path[halt][2]) for p in path[halt:halt + 200]) <= 0.5


def test_limits_file_is_checked(tmp_path):
    f = tmp_path / "safety.yaml"
    text = (L.PATH).read_text()
    f.write_text(text.replace("diver_min_distance_m: 2.0", "diver_min_distance_m: 1.0"))
    with pytest.raises(ValueError):
        Limits.load(f)
    f.write_text(text.replace("pose: 0.5", "pose: .nan"))
    with pytest.raises(ValueError):
        Limits.load(f)
    assert replace(L, depth_max_m=9).depth_max_m == 9
