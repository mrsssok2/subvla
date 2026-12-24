"""The pilot as a node: the scripted baseline, or the VLA with its flag (subvla_core/nodes.py, make_pilot)."""
import json

from sensor_msgs.msg import Image

from subvla_core.nodes import PilotLogic, to_json
from subvla_ros.common import LATCHED, Base, from_image, spin, text


class PilotNode(Base):
    def __init__(self):
        super().__init__("pilot")
        self.logic, self.n = PilotLogic(), 0
        self.command, self.say = self.out("command"), self.out("say", qos=LATCHED)
        self.listen("instruction", lambda m: self.logic.on_instruction(json.loads(m.data)), qos=LATCHED)
        for name in ("joints", "divers", "water"):
            self.listen(name, lambda m, n=name: self.logic.on_text(n, m.data))
        for name in ("front", "hand", "sonar"):
            self.listen(name, lambda m, n=name: self.logic.on_picture(n, from_image(m)), Image)
        self.listen("state", self.on_state)

    def on_state(self, m):
        self.logic.on_text("state", m.data)
        self.n += 1
        if self.n % 2:
            return
        command, says = self.logic.tick()
        if command is not None:
            self.command.publish(text(to_json(command)))
        for s in says:
            self.get_logger().info(f"says {s}")
            self.say.publish(text(s))


def main():
    spin(PilotNode)
