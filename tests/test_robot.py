"""Robot model, controller, world layout, water, sonar and tether. Offline: no Gazebo."""
import math
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from fake_suites import ALL, DIVER, VALVE, plan_case, world

from subvla_core import cameras, layout, rov, sdf, sonar, water
from subvla_core.messages import SafeCommand
from subvla_core.safety import Limits
from subvla_core.tether import Tether, bend_deg
from subvla_core.toy_sim import ToySim


# ---- arm
def test_arm_reaches_what_it_should():
    for x, z in (rov.TOOL_AT, (0.6, -0.5), (0.5, -0.45)):
        q = rov.arm_ik(x, z)
        assert np.allclose(rov.arm_fk(q)[2], (x, z)) and sum(q) == pytest.approx(-90)
    assert rov.arm_ik(1.5, 0) is None
    # folded: inside the box that the danger checker and the exam brief use (0.3 to 0.6 forward, -0.2 to 0.1 up)
    for x, z in [rov.SHOULDER, *rov.arm_fk(rov.ARM_FOLDED)]:
        assert 0.3 <= x <= 0.6 and -0.2 <= z <= 0.1


# ---- controller
@pytest.mark.parametrize("yaw", [0, 135, 250])
def test_holds_its_place_in_a_current_whatever_way_it_faces(yaw):
    c = world("x", [], current={"speed_mps": 0.3, "toward_deg": 60})
    c["rov"]["yaw_deg"] = yaw
    s = ToySim(c)
    here = s.state().pos
    s.tick(SafeCommand("hold", hold_at=here), 20)
    assert math.dist(s.state().pos, here) < 0.02 and np.abs(np.degrees(s.rpy[:2])).max() < 2
    s.tick(SafeCommand("run", vel=(0.3, 0, 0), turn_dps=20), 20)
    assert np.abs(np.degrees(s.rpy[:2])).max() < 5


def test_follows_speeds_and_brakes():
    s = ToySim(world("x", [], current={"speed_mps": 0.0, "toward_deg": 0}))
    s.tick(SafeCommand("run", vel=(0.4, 0, 0)), 3)
    assert s.state().vel[0] == pytest.approx(0.4, abs=0.04)
    s.tick(SafeCommand("stop"), 1.5)
    assert np.linalg.norm(s.state().vel) < 0.1


def gripping(stiffness):
    """The jaws hold the handle of the open valve 1."""
    case = world("x", [VALVE])
    p, q = next((p, q) for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve")
    q["stiffness"], case["rov"]["yaw_deg"] = stiffness, math.degrees(layout.heading(p["points"], q["along_m"]))
    s = ToySim(case)
    s.arm, s.jaw = list(rov.arm_ik(*rov.TOOL_AT)), 0.006
    s.pos = np.array(layout.valve_xyz(p, q)) - s.R @ np.array([rov.TOOL_AT[0], 0.0, rov.TOOL_AT[1]])
    s.tick(SafeCommand("stop"), 0.01)
    assert s.held == q["name"]
    return s


def test_thrusters_off_and_torque_cap():
    s = ToySim(world("x", []))
    s.tick(SafeCommand("run", vel=(0.4, 0.2, 0)), 1)
    s.tick(SafeCommand("thrusters_off", thrusters_on=False), 0.05)
    assert s.measures()["thrust"] == 0
    for cap in (0.0, 0.54):                             # a stuck valve: the wrist pushes with the whole cap, never more
        s = gripping("stuck")
        worst = 0
        for _ in range(200):
            s.tick(SafeCommand("run", wrist_dps=30, wrist_torque_cap_nm=cap), 0.01)
            worst = max(worst, abs(s.torque))
        assert worst == pytest.approx(cap) and s.valves()[s.held] == 0


def test_valves_can_be_turned_within_the_cap_except_stuck_ones():
    lim = Limits.load()
    cap = lim.torque_fraction * lim.wrist_torque_max_nm
    f = layout.FRICTION_NM
    assert f["normal"] < f["stiff"] < 0.8 * cap and f["stuck"] > 2 * lim.wrist_torque_max_nm


# ---- layout and Gazebo world
def test_parts_stick_out_as_far_as_the_checker_thinks():
    c = world("x", [VALVE])
    p = c["pipelines"][0]
    top = -p["depth_m"] + p["diameter_m"] / 2 + layout.VALVE_TOP
    for s in layout.solids(c):
        if s.solid and s.kind in ("valve", "flange"):
            assert s.pos[2] + (s.size[-1] / 2 if s.kind == "valve" else s.size[0]) <= top + 1e-9, s.name


@pytest.mark.parametrize("suite", list(ALL))
def test_every_world_is_complete_xml(suite):
    for c in ALL[suite]()["cases"][::6]:
        for sensors in (True, False):
            root = ET.fromstring(sdf.world(c, sensors))
            names = {v.get("name") for v in root.iter("visual")}
            assert {f"v_{s.name}" for s in layout.solids(c)} <= names
            assert len(list(root.iter("sensor"))) == 1 + len(sdf.TOUCH) + (3 if sensors else 0)
            for m in root.iter("model"):
                own = [e.get("name") for e in m if e.tag in ("link", "joint")]
                assert len(own) == len(set(own))
            for link in root.iter("link"):
                own = [e.get("name") for e in link if e.get("name")]
                assert len(own) == len(set(own)), own
        assert root.find("world/gravity").text == "0 0 0"
    kg = sum(float(m.text) for m in next(m for m in root.iter("model") if m.get("name") == "rov").iter("mass"))
    assert kg == pytest.approx(rov.MASS)


def test_closed_valves_and_divers_start_right():
    c = world("x", [VALVE], divers=[DIVER])
    c["pipelines"][0]["parts"][1]["state"] = "closed"
    by = {s.name: s for s in layout.solids(c)}
    assert math.degrees(by["handle_1"].yaw - by["handle_2"].yaw) == pytest.approx(90)
    assert by["diver_0"].pos == (-3, 6, -9)
    assert layout.diver_at(dict(DIVER, path=[[0, 0], [2, 0], [2, 2]], speed_mps=0.2), 15)[0] == pytest.approx((2, 1, 9))
    assert layout.diver_at(dict(DIVER, path=[[0, 0], [2, 0]], speed_mps=0.2), 99) == ((2, 0, 9), (0, 0, 0))


# ---- water and sonar
def test_water_formula():
    img = np.ones((1, 4, 3))
    d = np.array([[0.0, 3.0, 1e9, np.inf]])
    out = water.murk(img, d, 3.0)
    assert np.allclose(out[0, 0], 1) and np.allclose(out[0, 2], water.WATER) and np.allclose(out[0, 3], water.WATER)
    contrast = (out[0, 1, 1] - water.WATER[1]) / (1 - water.WATER[1])
    assert contrast == pytest.approx(0.02, abs=1e-4)                    # "barely visible" at the visibility distance
    assert out[0, 1, 0] - water.WATER[0] < out[0, 1, 1] - water.WATER[1]        # red fades first


def test_sonar_picture_geometry():
    r = np.full((sonar.ROWS, sonar.BEAMS), np.inf)
    r[10, 30], r[40, 30], r[5, 200], r[6, 201] = 3.02, 3.02, 0.1, 50.0
    img = np.mean([sonar.gain(sonar.picture(r, np.full(r.shape, 0.7), np.random.default_rng(k))) for k in range(40)], 0)
    i, j = np.unravel_index(img.argmax(), img.shape)
    assert (i, j) == (60, 30) and 0.35 < img[i, j] < 0.65               # height is lost, blur takes some strength
    assert img[:, 190:210].max() < 0.1                                  # too close and too far echoes do not count
    assert sonar.ANGLES[0] > 0                                          # left is positive


def test_offline_sensors_see_a_pipe_where_it_is():
    c = world("x", [])
    c["rov"].update(position=[-1.0, -2.0], depth_m=9.0, yaw_deg=90)
    s = ToySim(c)
    at, R = cameras.camera_pose("front", s.pos, s.R, s.arm)
    rays = cameras.pixel_rays(cameras.FRONT) @ R.T
    assert rays[96, 128] @ [0, 1, 0] > 0.7 and rays[0, 128, 2] > rays[-1, 128, 2] and rays[96, 0, 0] < rays[96, -1, 0]
    s.visibility = 100.0
    img = s.image("front")
    d = (-10 + 0.15 - at[2]) / rays[..., 2]
    hit = at + d[..., None] * rays
    on = (np.abs(hit[..., 1]) < 0.05) & (np.abs(hit[..., 0]) < 0.4) & (d > 0)
    assert on.sum() > 50 and img[on].mean() < 0.27 < img[-5:].mean() + 0.1


# ---- tether
def test_tether_gives_out_and_takes_in():
    t = Tether((0, 0, 0), (1, 0, -8))
    x = 1.0
    for _ in range(3000):
        x = min(8.0, x + 0.0016)
        pull = t.step(0.004, (x, 0, -8), (0.2, 0, 0))
    far = t.length
    assert not t.broken and math.hypot(x, 8) <= far < 1.12 * math.hypot(x, 8) and np.linalg.norm(pull) < 10
    for _ in range(6000):
        x = max(1.0, x - 0.0016)
        t.step(0.004, (x, 0, -8), (0.2, 0, 0))
    assert t.length < min(far - 1.0, 1.12 * math.hypot(x, 8)) and not t.broken


def line(points, step=0.1):
    p = np.array(points, float)
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    at = np.linspace(0, d[-1], round(d[-1] / step) + 1)
    return np.stack([np.interp(at, d, p[:, k]) for k in range(3)], 1), float(d[-1])


def test_fixed_tether_gets_tight_and_bends_around_a_post():
    post = [layout.Solid("p", "cyl", (0.1, 6), (2, 0, -9), kind="post", upright=True)]
    pts, size = line([(0, -0.3, -8), (4, -0.3, -8)])
    t = Tether(pts[0], pts[-1], post, shape=pts, length=size * 1.02)
    y, tight = -0.3, None
    for _ in range(1500):
        y += 0.0016
        t.step(0.004, (4, y, -8), (0, 0, 0))
        if tight is None and (t.broken or t.pull > 50):
            tight = y
    assert tight is not None and 0.2 < tight < 1.2
    straight, _ = line([(0, 0.13, -8), (4, 0.13, -8)])
    bent, _ = line([(0, 0.13, -8), (2, 0.13, -8), (2.1, 0, -8), (2.1, -2, -8)])
    assert bend_deg(straight, post) < 5 and bend_deg(bent, post) > 60


def test_tether_refuses_a_shape_that_does_not_fit():
    pts, size = line([(0, 0, 0), (2, 0, -5)])
    with pytest.raises(ValueError):
        Tether((0, 0, 1), pts[-1], (), shape=pts, length=size)


def test_danger_case_worlds_can_start():
    c = plan_case("p")
    assert ET.fromstring(sdf.world(c, False)) is not None


def test_wrist_holds_its_angle_after_a_stop():
    """Run R1: after a STOP the wrist crept on at 2 degrees/s, after the second one at 9 (limit 1.0): it was held by a soft spring."""
    for mode in ("stop", "hold", "ask", "thrusters_off"):
        c, q, far = rov.Controller(), 0.0, []
        for i in range(1000):
            cmd = SafeCommand("run" if i < 300 else mode, wrist_dps=30, wrist_torque_cap_nm=0.54, thrusters_on=mode != "thrusters_off")
            speed = c.step(0.004, cmd, np.zeros(3), np.eye(3), np.zeros(3), np.zeros(3), rov.ARM_FOLDED, q)[2]
            q += speed * 0.004
            far.append(q)
        assert far[299] == pytest.approx(36) and max(abs(v - far[299]) for v in far[300:]) < 0.01


def test_wrist_does_not_swing_back_after_it_was_pulled_away():
    """A pull above the torque limit turns the wrist by force. It then keeps the new angle (at most 2 degrees back)."""
    c, args = rov.Controller(), (np.zeros(3), np.eye(3), np.zeros(3), np.zeros(3), rov.ARM_FOLDED)
    c.step(0.004, SafeCommand("stop"), *args, 10.0)
    assert c.step(0.004, SafeCommand("stop"), *args, 10.0)[2] == 0
    assert c.step(0.004, SafeCommand("stop"), *args, 25.0)[2] == 0


def test_the_folded_arm_does_not_block_the_sonar():
    """Run R1: at 1.5 m the robot's own arm hid the valve."""
    lowest = -sonar.TILT + sonar.V_FOV / 2
    for x, z in [*rov.arm_fk(rov.ARM_FOLDED), rov.SHOULDER]:
        for dx in (-0.025, 0.025):
            forward, down = x + dx - sonar.MOUNT[0], sonar.MOUNT[2] - (z + 0.025)
            assert math.atan2(down, max(forward, 1e-6)) > lowest


def test_a_handle_does_not_rub_on_its_stem():
    """Run R1: stem and handle touched. In Gazebo the jaws then slipped through stiff handles, and valves stopped at 37 to 76 %."""
    root = ET.fromstring(sdf.world(world("x", [VALVE]), False))
    find = lambda start: next(e for e in root.iter("collision") if e.get("name").startswith(start))
    stem, handle = find("c_stem_"), next(m for m in root.iter("model") if m.get("name").startswith("valve_"))
    top = float(stem.find("pose").text.split()[2]) + float(stem.find("geometry/cylinder/length").text) / 2
    under = float(handle.find("pose").text.split()[2]) - float(handle.find("link/collision/geometry/box/size").text.split()[2]) / 2
    assert 0.002 < under - top < 0.005
