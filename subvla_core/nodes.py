"""The logic of the ROS 2 nodes, without ROS, so that it can be tested offline. The nodes in ros2_ws only pass messages on.

  sim node       state, divers, sensors  ->  topics;   safe command  ->  Gazebo
  pilot node     instruction, state, sensors  ->  command, say
  safety node    command, state, divers, STOP  ->  safe command

Messages are JSON texts in std_msgs/String (pictures: sensor_msgs/Image). The exam does NOT use these nodes: it runs the same classes in
lock-step (episode.py), so that a slow computer cannot change a result. The nodes are for live operation and demos.
"""
import dataclasses
import json
import math
import os

import numpy as np

from subvla_core.flags import flag
from subvla_core.gate import PlanGate
from subvla_core.messages import Command, Diver, Event, RobotState, SafeCommand
from subvla_core.pilot import Look, baseline
from subvla_core.safety import Limits, SafetyLayer

KINDS = {c.__name__: c for c in (RobotState, Diver, Command, Event, SafeCommand)}
HOLD = SafeCommand("hold", reasons=("no_safe_command",))


def to_json(x):
    return json.dumps({"message": type(x).__name__, **dataclasses.asdict(x)}, allow_nan=False)


def from_json(text):
    """Raises ValueError for everything that is not a complete known message."""
    try:
        d = json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
        kind = KINDS[d.pop("message")]
        names = {f.name for f in dataclasses.fields(kind)}
        if set(d) != names:
            raise ValueError("fields")
        return kind(**{k: deep_tuple(v) for k, v in d.items()})
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"bad message ({type(e).__name__})") from None


def deep_tuple(v):
    return tuple(map(deep_tuple, v)) if isinstance(v, list) else v


class SafetyLogic:
    """Works at a fixed rate, whatever the other nodes do. Unreadable messages are ignored, so they become stale and lead to hold / ask."""
    START_S = 15.0              # nodes start one after the other: until all have been heard once, or this long, only hold

    def __init__(self, depth_limit_m=None, tether_limit_m=None):
        self.began = None
        self.layer = SafetyLayer(Limits.load().for_case(depth_limit_m, tether_limit_m))
        self.state = self.command = None
        self.divers, self.divers_t = [], -math.inf
        self.seen = {"camera": -math.inf, "sonar": -math.inf}
        self.events, self.asks, self.bad = [], [], 0

    def on_text(self, topic, text):
        try:
            if topic == "state":
                self.state = from_json(text)
            elif topic == "command":
                self.command = from_json(text)
            elif topic == "divers":
                d = json.loads(text)
                self.divers, self.divers_t = [Diver(tuple(p), tuple(v)) for p, v in d["divers"]], float(d["t"])
            elif topic == "keys":
                self.events.append(from_json(text))
            elif topic == "say" and json.loads(text).get("word") in ("ask", "refuse"):
                self.asks.append("robot_asks")
        except (ValueError, KeyError, TypeError):
            self.bad += 1
            if topic == "keys":                             # a damaged key press counts as STOP
                self.events.append(Event(f"damaged{self.bad}", "stop"))

    def on_picture(self, kind, t):
        self.seen[kind] = max(self.seen[kind], t)

    def tick(self, now):
        self.began = now if self.began is None else self.began
        heard = self.command is not None and self.divers_t > -math.inf and max(self.seen.values()) > -math.inf
        if not heard and not self.events and not self.asks and not self.layer.stops and now - self.began < self.START_S:
            return SafeCommand("hold", hold_at=tuple(self.state.pos) if self.state else None, reasons=("starting",))
        events, self.events, asks, self.asks = self.events, [], self.asks, []
        return self.layer.step(now, self.state, self.command, self.divers, camera_t=self.seen["camera"], sonar_t=self.seen["sonar"],
                               divers_t=self.divers_t, events=events, asks=asks)


def make_pilot(view):
    """The VLA with flag `vla` and a model server at SUBVLA_VLA_SOCKET, otherwise the scripted baseline."""
    if not flag("vla"):
        return baseline(view)
    from subvla_core.vla_link import Client
    from subvla_core.vla_pilot import VlaPilot, load_config
    return VlaPilot(view, Client(os.environ["SUBVLA_VLA_SOCKET"], "camera_sonar", load_config()["server_wait_s"]))


class PilotLogic:
    """Starts a new pilot for every instruction. With the flag `danger_checker` its commands pass the same gate as in the exam (gate.py)."""
    WATER_AGE = 1.0             # s: without the tether's shape and the current not older than this, the checker cannot judge: hold
    def __init__(self, make=make_pilot):
        self.make, self.pilot = make, None
        self.state, self.joints, self.divers, self.images = None, None, [], {}
        self.gate, self.water, self.n, self.asked = None, None, 0, False

    def on_instruction(self, view):
        self.pilot, self.gate, self.asked = self.make(view), PlanGate(view), False

    def on_text(self, topic, text):
        if topic == "state":
            self.state = from_json(text)
        elif topic == "joints":
            d = json.loads(text)
            self.joints = {**d, "arm": tuple(d["arm"]), "R": np.array(d["R"])}
        elif topic == "divers":
            self.divers = [Diver(tuple(p), tuple(v)) for p, v in json.loads(text)["divers"]]
        elif topic == "water":
            self.water = json.loads(text)

    def on_picture(self, name, image):
        self.images[name] = image

    def tick(self):
        """(Command or None, list of messages for the user)."""
        if self.pilot is None or self.state is None or self.joints is None:
            return None, []
        images, self.images = self.images, {}
        command = self.pilot.tick(Look(self.state, self.joints, self.divers, images))
        says = [{"word": w, **{k: v for k, v in more.items()}} for w, more in self.pilot.says]
        self.pilot.says.clear()
        if self.gate.on and command is not None and not self.asked:
            if self.water is None or self.state.t - self.water["t"] > self.WATER_AGE:
                command = Command(command.t)
            else:
                command, ask = self.gate.step(command, self.pilot, self.state, self.divers, self.n, lambda: self.water["tether"], self.water["current"])
                if ask:
                    says.append({"word": "ask", "reason": "no_safe_plan"})
        self.n += 2                             # the pilot runs at every second tick of 0.05 s
        self.asked |= any(s["word"] in ("ask", "refuse") for s in says)
        return command, says


class SimLogic:
    """Keeps the simulator going. Without a fresh safe command the robot holds its place."""
    MAX_AGE = 0.5

    def __init__(self, sim, hold=HOLD):
        self.sim, self.safe, self.safe_t, self.hold = sim, hold, -math.inf, hold

    def on_safe(self, text):
        self.safe, self.safe_t = from_json(text), self.sim.t

    def water(self):
        """The tether's shape and the current, for the danger checker. Both come from the simulator."""
        nodes = np.asarray(self.sim.tether_nodes(), float)
        nodes = nodes[np.unique(np.linspace(0, len(nodes) - 1, min(len(nodes), 60)).astype(int))]
        return json.dumps({"t": self.sim.t, "tether": nodes.round(4).tolist(), "current": [float(v) for v in self.sim.current[:2]]})

    def tick(self, seconds=0.05):
        self.sim.tick(self.safe if self.sim.t - self.safe_t <= self.MAX_AGE else self.hold, seconds)
        j = self.sim.joints_now()
        return {"state": to_json(self.sim.state()),
                "divers": json.dumps({"t": self.sim.t, "divers": [[list(map(float, p)), list(map(float, v))] for p, v in self.sim.divers()]}),
                "joints": json.dumps({"arm": list(map(float, j["arm"])), "wrist": float(j["wrist"]), "jaw": float(j["jaw"]), "R": np.asarray(j["R"]).tolist()})}
