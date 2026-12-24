"""The only node whose commands the robot obeys. STOP: publish an Event of kind "stop" on /subvla/keys (scripts/stop.sh)."""
import json

from sensor_msgs.msg import Image

from subvla_core.nodes import SafetyLogic, to_json
from subvla_ros.common import LATCHED, Base, spin, stamp, text


class SafetyNode(Base):
    def __init__(self):
        super().__init__("safety")
        self.logic, self.now = SafetyLogic(), 0.0
        self.safe = self.out("safe_command")
        for name in ("command", "divers", "say"):
            self.listen(name, lambda m, n=name: self.logic.on_text(n, m.data))
        self.listen("keys", lambda m: self.logic.on_text("keys", m.data), qos=LATCHED)
        self.listen("instruction", self.limits, qos=LATCHED)
        self.listen("state", self.on_state)
        for name, kind in (("front", "camera"), ("hand", "camera"), ("sonar", "sonar")):
            self.listen(name, lambda m, k=kind: self.logic.on_picture(k, stamp(m)), Image)

    def limits(self, m):
        """Limits of this mission; SafetyLayer only accepts stricter ones. STOPs received so far stay."""
        view, old = json.loads(m.data), self.logic
        self.logic = SafetyLogic(view["depth_limit_m"], view["tether_limit_m"])
        self.logic.layer.stops, self.logic.layer.seen, self.logic.events = old.layer.stops, old.layer.seen, old.events

    def on_state(self, m):
        """The simulator's clock drives the safety layer: one decision per state."""
        self.logic.on_text("state", m.data)
        if self.logic.state is not None:
            self.now = max(self.now, self.logic.state.t)
        self.safe.publish(text(to_json(self.logic.tick(self.now))))


def main():
    spin(SafetyNode)
