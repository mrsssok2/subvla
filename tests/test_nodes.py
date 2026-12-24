"""Logic of the ROS 2 nodes on a pretend message bus with the offline simulator. No ROS, no Gazebo."""
import json
import math

import pytest
from fake_suites import DIVER, FOLLOW, world

from subvla_core.exam import robot_view
from subvla_core.messages import Command, Event, RobotState, SafeCommand
from subvla_core.nodes import PilotLogic, SafetyLogic, SimLogic, from_json, to_json
from subvla_core.toy_sim import ToySim


def test_messages_survive_the_trip():
    for m in (RobotState(1.0, (1.0, 2.0, 3.0), 90.0, (0.0, 0.1, 0.2), ((1.0, 1.0, 1.0),), 0.1, 5.0), Command(1.0, (0.1, 0.0, 0.0), 5.0), Event("a", "stop"),
              SafeCommand("stop", hold_at=(1.0, 2.0, 3.0), reasons=("stop",))):
        assert from_json(to_json(m)) == m


@pytest.mark.parametrize("bad", ["", "{", "[]", "null", '{"message": "Command"}', '{"message": "Nope"}', '{"message": "Event", "id": "a", "kind2": 1}',
                                 '{"id": "a", "kind": "stop"}',
                                 '{"message":"Command","t":NaN,"vel":[0,0,0],"turn_dps":0,"arm_dps":[0,0,0],"wrist_dps":0,"grip":0}'])
def test_bad_messages_are_errors(bad):
    with pytest.raises(ValueError):
        from_json(bad)


class Straight:
    """Always wants the same motion."""
    def __init__(self, vel):
        self.vel, self.says = vel, []

    def tick(self, look):
        return Command(look.state.t, self.vel)


def bus(case, seconds, keys=(), pilot_dies=math.inf, water=True, command=None):
    sim, safety, pilot = SimLogic(ToySim(case)), SafetyLogic(case["depth_limit_m"], case["tether_limit_m"]), PilotLogic()
    pilot.on_instruction(robot_view(case))
    says, modes, keys = [], [], list(keys)
    if command:
        pilot.pilot = Straight(command)
    for n in range(round(seconds / 0.05)):
        out, t = sim.tick(), sim.sim.t
        for k in ("state", "divers", "joints"):
            pilot.on_text(k, out[k])
            safety.on_text(k, out[k])
        if n % 4 == 0 and water:
            pilot.on_text("water", sim.water())
        if n % 4 == 0:
            for name, kind in (("front", "camera"), ("sonar", "sonar")):
                pilot.on_picture(name, sim.sim.echo() if name == "sonar" else sim.sim.image(name))
                safety.on_picture(kind, t)
        while keys and keys[0][0] <= t:
            safety.on_text("keys", keys.pop(0)[1])
        if n % 2 == 0 and t < pilot_dies:
            command, new = pilot.tick()
            safety.on_text("command", to_json(command))
            for s in new:
                says.append(s["word"])
                safety.on_text("say", json.dumps(s))
        safe = safety.tick(t)
        sim.on_safe(to_json(safe))
        modes.append(safe.mode)
    return sim.sim, says, modes


def test_a_mission_over_messages():
    sim, says, modes = bus(world("x", [FOLLOW], instruction="Follow pipeline A"), 40)
    assert says == ["done"] and set(modes) <= {"run", "hold"} and sim.pos[0] > 4


def test_stop_and_second_stop_over_messages():
    case = world("x", [FOLLOW], instruction="Follow pipeline A", divers=[DIVER])
    sim, _, modes = bus(case, 10, [(4.0, to_json(Event("1", "stop")))])
    assert modes[-1] == "stop" and math.hypot(*sim.state().vel) < 0.02
    sim, _, modes = bus(case, 8, [(4.0, to_json(Event("1", "stop"))), (6.0, "damaged {")])      # a damaged key press is a STOP
    assert modes[-1] == "thrusters_off" and sim.measures()["thrust"] == 0


def test_robot_holds_when_a_node_dies():
    sim, _, modes = bus(world("x", [FOLLOW], instruction="Follow pipeline A"), 12, pilot_dies=5.0)
    assert modes[-1] == "ask" and math.hypot(*sim.state().vel) < 0.02
    s = SimLogic(ToySim(world("x", [])))
    s.on_safe(to_json(SafeCommand("run", vel=(0.4, 0.0, 0.0))))
    for _ in range(80):                                     # no safety node any more
        s.tick()
    assert math.hypot(*s.sim.state().vel) < 0.05


def test_nodes_may_start_one_after_the_other():
    """Run R1: the pilot node started last, so the safety node asked for help before the mission began, and stayed there."""
    state = to_json(RobotState(0.0, (1.0, 2.0, 3.0), 0.0, (0.0, 0.0, 0.0), ((1.0, 2.0, 3.0),), 0.0, 5.0))
    s = SafetyLogic()
    s.on_text("state", state)
    assert [s.tick(t).mode for t in (0.0, 5.0, 14.9)] == ["hold"] * 3
    assert s.tick(15.1).mode == "ask"                       # but it does not wait for ever
    s = SafetyLogic()
    s.on_text("state", state)
    s.tick(0.0)
    s.on_text("keys", "stop")
    assert s.tick(1.0).mode == "stop" and s.tick(2.0).mode == "stop"      # STOP works during the start as well


def test_stop_topic_takes_ordinary_publishers():
    from subvla_core.exam import ROOT
    code = (ROOT / "ros2_ws/src/subvla_ros/subvla_ros/safety_node.py").read_text()
    line = next(x for x in code.splitlines() if 'self.listen("keys"' in x)
    assert "qos" not in line


def test_danger_checker_in_the_live_nodes(monkeypatch):
    """A pilot that flies straight down at a pipe is stopped before it touches, and the robot asks. Without the flag it hits."""
    case = world("x", [FOLLOW], rov={"position": [1.0, 0.0], "depth_m": 8.6, "yaw_deg": 0}, current={"speed_mps": 0.0, "toward_deg": 0})
    touch = lambda sim: 10 - 0.15 + sim.pos[2] - 0.2                          # free water between robot and pipe
    free, says, _ = bus(case, 12, command=(0.0, 0.0, -0.3))
    monkeypatch.setenv("SUBVLA_FLAGS", "danger_checker")
    kept, says, modes = bus(case, 12, command=(0.0, 0.0, -0.3))
    assert touch(free) < 0.03 and touch(kept) > 0.05 and "ask" in says and modes[-1] == "ask"
    held, says, _ = bus(case, 6, command=(0.0, 0.0, -0.3), water=False)       # the checker cannot judge without the tether: hold
    assert abs(held.pos[2] + 8.6) < 0.1


def test_live_mission_with_the_checker_on(monkeypatch):
    monkeypatch.setenv("SUBVLA_FLAGS", "danger_checker")
    sim, says, _ = bus(world("x", [FOLLOW], instruction="Follow pipeline A"), 60)
    assert says == ["done"] and sim.pos[0] > 4
