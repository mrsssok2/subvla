"""Runs the simulator (parameter sim: gazebo or toy) for a case file and publishes what sensors and state show."""
import yaml
from sensor_msgs.msg import Image

from subvla_core.exam import robot_view
from subvla_core.nodes import SimLogic
from subvla_ros.common import LATCHED, Base, spin, text, to_image

TICK = 0.05


class SimNode(Base):
    def __init__(self):
        super().__init__("sim")
        with open(self.declare_parameter("case", "").value) as f:
            case = yaml.safe_load(f)
        if self.declare_parameter("sim", "gazebo").value == "gazebo":
            from subvla_core.gazebo_sim import GazeboSim as Sim
        else:
            from subvla_core.toy_sim import ToySim as Sim
        self.logic, self.n = SimLogic(Sim(case)), 0
        self.texts = {k: self.out(k) for k in ("state", "divers", "joints", "water")}
        self.pictures = {k: self.out(k, Image) for k in ("front", "hand", "sonar")}
        self.listen("safe_command", lambda m: self.logic.on_safe(m.data))
        view = robot_view(case)
        self.task = self.out("instruction", qos=LATCHED)
        self.task.publish(text(view))
        self.create_timer(TICK, self.tick)

    def tick(self):
        for k, v in self.logic.tick(TICK).items():
            self.texts[k].publish(text(v))
        sim = self.logic.sim
        if self.n % 4 == 0:
            self.texts["water"].publish(text(self.logic.water()))
            for k in ("front", "hand"):
                self.pictures[k].publish(to_image(sim.image(k), sim.t))
            self.pictures["sonar"].publish(to_image(sim.echo(), sim.t))
        self.n += 1


def main():
    spin(SimNode)
