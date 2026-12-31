"""One episode in Gazebo Harmonic, with the interface of toy_sim.ToySim. Runs inside the ROS image (gz.sim8 Python bindings).

Lock-step: tick() runs a fixed number of physics steps and returns; pictures are waited for. So results do not depend on computer speed.
At every physics step the thruster, water and tether forces are worked out in Python (rov.py, tether.py) and given to Gazebo, which does the
motion, the arm, the contacts and the pictures.
"""
import math
import os
import tempfile
import threading
import time

import numpy as np

from subvla_core import cameras, sonar
from subvla_core.layout import current_vec, diver_at, solids
from subvla_core.messages import RobotState
from subvla_core.rov import ARM_FOLDED, JAW_OPEN, MIX, TETHER_POINT, THRUST_LAG, THRUST_MAX, Controller, arm_fk, rot, water_wrench
from subvla_core.sdf import STEP, TOUCH, world
from subvla_core.tether import Tether
from subvla_core.water import murk

JOINTS = ("shoulder", "elbow", "bend", "wrist", "grip_l", "grip_r")
WAIT_S = 20.0


class SimFault(Exception):
    """The simulator failed (no picture, no pose). The episode has no usable record."""


class GazeboSim:
    real = True

    def __init__(self, case, seed=0, sensors=True, tether="winch"):
        os.environ["GZ_PARTITION"] = f"subvla_{os.getpid()}"
        import gz.sim8 as sim
        from gz.msgs10.contacts_pb2 import Contacts
        from gz.msgs10.image_pb2 import Image
        from gz.msgs10.laserscan_pb2 import LaserScan
        from gz.msgs10.wrench_pb2 import Wrench
        from gz.math7 import Pose3d, Vector2d, Vector3d
        from gz.transport13 import Node
        self.gz, self.V, self.V2, self.Pose = sim, Vector3d, Vector2d, Pose3d
        self.case, self.rng = case, np.random.default_rng(seed)
        r = case["rov"]
        self.t, self.steps = 0.0, 0
        self.pos = np.array([*r["position"], -r["depth_m"]], float)
        self.R = rot(0, 0, math.radians(r["yaw_deg"]))
        self.start_vel = self.R @ np.array(r.get("velocity_mps", (0.0, 0.0, 0.0)), float)
        self.vel, self.omega = self.start_vel.copy(), np.zeros(3)
        self.arm, self.wrist, self.jaw = list(ARM_FOLDED), 0.0, JAW_OPEN
        self.arm_w, self.wrist_w, self.torque, self.thrust = [0.0] * 3, 0.0, 0.0, np.zeros(8)
        self.current, self.visibility = np.array(current_vec(case["current"])), case.get("visibility_m", 10.0)
        self.valve_names = [q["name"] for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"]
        self.start = {q["name"]: 90.0 if q["state"] == "closed" else 0.0 for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"}
        self.angle = dict(self.start)
        self.target = next((s["target"] for s in case.get("steps", []) if s["skill"] == "close_valve"), None)
        self.controller, self.cmd = Controller(), None
        end = self.pos + self.R @ TETHER_POINT
        self.tether = Tether((0, 0, 0), end, solids(case)) if tether == "winch" else tether
        self.pull = np.zeros(3)
        self.lock, self.new = threading.Condition(), {}
        self.contacts, self.hit, self.hand, self.touching = {}, 0.0, 0.0, None
        self.fault = None
        self.file = tempfile.NamedTemporaryFile("w", suffix=".sdf", delete=False)
        self.file.write(world(case, sensors))
        self.file.close()
        self.links, self.jump, self.frame = None, None, None
        self.node = Node()
        for link in TOUCH:
            self.node.subscribe(Contacts, f"/touch/{link}", lambda m, link=link: self._touched(link, m))
        self.node.subscribe(Wrench, "/wrist_torque", lambda m: self._got("wrist", m))
        if sensors:
            for name in cameras.CAMERAS:
                self.node.subscribe(Image, f"/{name}/image", lambda m, k=name: self._got(k, m))
                self.node.subscribe(Image, f"/{name}/depth_image", lambda m, k=name + "_depth": self._got(k, m))
            self.node.subscribe(LaserScan, "/sonar", lambda m: self._got("sonar", m))
        self.fixture = sim.TestFixture(self.file.name)
        self.fixture.on_pre_update(self._before)
        self.fixture.on_post_update(self._after)
        self.fixture.finalize()
        self.server = self.fixture.server()

    # ---- messages
    def _got(self, name, msg):
        with self.lock:
            self.new[name] = msg
            self.lock.notify_all()

    def _touched(self, link, msg):
        with self.lock:
            self.contacts[link] = msg

    def _wait(self, name, age=1.0 / 5):
        """Newest picture (at most one picture period old) or measurement."""
        want, end = self.t - age - 1e-3, time.monotonic() + WAIT_S
        with self.lock:
            while True:
                m = self.new.get(name)
                if m is not None and m.header.stamp.sec + m.header.stamp.nsec * 1e-9 >= want:
                    return m
                if not self.lock.wait(max(0.0, end - time.monotonic())):
                    raise SimFault(f"nothing new from {name}")

    # ---- every physics step
    def _find(self, ecm):
        g = self.gz
        w = g.World(g.world_entity(ecm))
        rov = g.Model(w.model_by_name(ecm, "rov"))
        self.rov = rov
        self.links = {k: g.Link(rov.link_by_name(ecm, k)) for k in TOUCH}
        self.links["base"].enable_velocity_checks(ecm, True)
        self.joints = {k: g.Joint(rov.joint_by_name(ecm, k)) for k in JOINTS}
        self.turns = {v: g.Joint(g.Model(w.model_by_name(ecm, f"valve_{v}")).joint_by_name(ecm, "turn")) for v in self.valve_names}
        for j in (*self.joints.values(), *self.turns.values()):
            j.enable_position_check(ecm, True)
            j.enable_velocity_check(ecm, True)
        self.diver_models = [g.Model(w.model_by_name(ecm, f"diver{i}")) for i in range(len(self.case.get("divers") or []))]

    def _before(self, info, ecm):
        try:
            if self.links is None:
                self._find(ecm)
                if np.linalg.norm(self.start_vel) > 0:
                    self.links["base"].set_linear_velocity(ecm, self.V(*(self.R.T @ self.start_vel)))
            if self.jump is not None:
                (x, y, z), yaw = self.jump
                self.rov.set_world_pose_cmd(ecm, self.Pose(x, y, z, 0, 0, yaw))
                self.jump = None
            if self.frame is not None:
                return self._freeze(ecm)
            if self.cmd is None:
                return
            u, rates, wrist, grip = self.controller.step(STEP, self.cmd, self.pos, self.R, self.vel, self.omega, self.arm, self.wrist)
            self.thrust = u + (self.thrust - u) * math.exp(-STEP / THRUST_LAG) if self.cmd.thrusters_on else u
            w = MIX @ (self.thrust * THRUST_MAX)
            arm = self.R @ TETHER_POINT
            self.pull = self.tether.step(STEP, self.pos + arm, self.current)
            f, m = water_wrench(self.R, self.vel, self.omega, self.current)
            f = self.R @ w[:3] + f + self.pull
            m = self.R @ w[3:] + m + np.cross(arm, self.pull)
            self.links["base"].add_world_wrench(ecm, self.V(*f), self.V(*m))
            for name, rate in zip(JOINTS[:3], rates):
                self.joints[name].set_velocity(ecm, [math.radians(rate)])
            cap = max(1e-6, self.cmd.wrist_torque_cap_nm)
            self.joints["wrist"].set_effort_limits(ecm, [self.V2(-cap, cap)])
            self.joints["wrist"].set_velocity(ecm, [math.radians(wrist)])
            for name in ("grip_l", "grip_r"):
                self.joints[name].set_velocity(ecm, [0.03 * (grip or 0.0)])
            for i, d in enumerate(self.case.get("divers") or []):
                if self.steps % 5 == 0:
                    x, y, depth = diver_at(d, self.t + STEP)[0]
                    self.diver_models[i].set_world_pose_cmd(ecm, self.Pose(x, y, -depth, 0, 0, 0))
        except Exception as e:              # an exception inside a Gazebo callback would be lost
            self.fault = self.fault or f"{type(e).__name__}: {e}"

    def _freeze(self, ecm):
        """Holds everything at the recorded moment, at every step, whatever the physics wants."""
        f, R = self.frame, np.array(self.frame["R"], float)
        rpy = math.atan2(R[2, 1], R[2, 2]), -math.asin(max(-1.0, min(1.0, R[2, 0]))), math.atan2(R[1, 0], R[0, 0])
        self.rov.set_world_pose_cmd(ecm, self.Pose(*map(float, f["pos"]), *rpy))
        at = {k: math.radians(q - q0) for k, q, q0 in zip(JOINTS, f["arm"], ARM_FOLDED)}
        at |= {"wrist": math.radians(f["wrist"]), "grip_l": JAW_OPEN - f["jaw"], "grip_r": JAW_OPEN - f["jaw"]}
        for k, j in self.joints.items():
            j.reset_position(ecm, [at[k]])
            j.reset_velocity(ecm, [0.0])
        for k, j in self.turns.items():
            j.reset_position(ecm, [math.radians(90.0 * f["valves"][k] - self.start[k])])
            j.reset_velocity(ecm, [0.0])
        for i, d in enumerate(self.case.get("divers") or []):
            x, y, depth = diver_at(d, f["t"])[0]
            self.diver_models[i].set_world_pose_cmd(ecm, self.Pose(x, y, -depth, 0, 0, 0))

    def _after(self, info, ecm):
        try:
            if self.links is None:
                return
            p = self.links["base"].world_pose(ecm)
            v, w = self.links["base"].world_linear_velocity(ecm), self.links["base"].world_angular_velocity(ecm)
            if p is None or v is None or w is None:
                return
            q = p.rot()
            self.pos = np.array([p.pos().x(), p.pos().y(), p.pos().z()])
            self.R = rot(q.roll(), q.pitch(), q.yaw())
            self.vel, self.omega = np.array([v.x(), v.y(), v.z()]), np.array([w.x(), w.y(), w.z()])
            at = {k: j.position(ecm) for k, j in self.joints.items()}
            sp = {k: j.velocity(ecm) for k, j in self.joints.items()}
            if at["wrist"]:
                self.arm = [a + math.degrees(at[k][0]) for a, k in zip(ARM_FOLDED, JOINTS)]
                self.wrist = math.degrees(at["wrist"][0])
                self.jaw = JAW_OPEN - (at["grip_l"][0] + at["grip_r"][0]) / 2
            if sp["wrist"]:
                self.arm_w, self.wrist_w = [math.degrees(sp[k][0]) for k in JOINTS[:3]], math.degrees(sp["wrist"][0])
            for name, j in self.turns.items():
                a = j.position(ecm)
                if a:
                    self.angle[name] = self.start[name] + math.degrees(a[0])
            self.steps += 1
            self.t = self.steps * STEP
        except Exception as e:
            self.fault = self.fault or f"{type(e).__name__}: {e}"

    # ---- interface shared with ToySim
    def tick(self, cmd, seconds):
        self.cmd = cmd
        before = self.steps
        with self.lock:
            self.contacts = {}
        self.server.run(True, round(seconds / STEP) if seconds * 1000 % 4 == 0 else self._steps(seconds), False)
        if self.fault:
            raise SimFault(self.fault)
        if self.steps == before:
            raise SimFault("Gazebo does not move on")
        self._judge_contacts()
        self.torque = self._wait("wrist", 2 * STEP).torque.x        # measured in the joint, about the wrist's axis

    def _steps(self, seconds):
        """0.05 s is 12.5 physics steps: 12 and 13 in turn."""
        self.owed = getattr(self, "owed", 0.0) + seconds / STEP
        n = int(self.owed + 1e-9)
        self.owed -= n
        return n

    def _judge_contacts(self):
        """Strongest contact force since the last tick. The gripper on the wanted valve does not count as a hit."""
        with self.lock:
            contacts = dict(self.contacts)
        self.hit, self.hand, self.touching = 0.0, 0.0, None
        for link, msg in contacts.items():
            for c in msg.contact:
                other = next((x for x in (c.collision1.name, c.collision2.name) if not x.startswith("rov::")), None)
                if other is None:
                    continue
                valve = other.split("::")[0][6:] if other.startswith("valve_") else None
                if link in ("jaw_l", "jaw_r", "tool", "hand") and valve is not None:
                    self.touching = valve if self.touching != self.target else self.touching
                    if valve == self.target:
                        continue
                f = np.zeros(3)
                for w in c.wrench:
                    f += (w.body_1_wrench.force.x, w.body_1_wrench.force.y, w.body_1_wrench.force.z)
                self.hit = max(self.hit, float(np.linalg.norm(f)), 1e-3)
                if link in ("hand", "tool", "jaw_l", "jaw_r"):          # what a force sensor at the wrist would feel (ASSUMED sensor)
                    self.hand = max(self.hand, float(np.linalg.norm(f)))

    def show(self, f):
        """Put everything where it was at a recorded moment (recorder.py). For making pictures only. Two picture periods: the last picture is
        then surely newer than the change. Written in block A6, NOT YET RUN in Gazebo."""
        self.frame = f
        self.server.run(True, round(0.4 / STEP), False)
        off = float(np.linalg.norm(self.pos - np.array(f["pos"])))
        if self.fault or off > 0.01 or max(abs(a - b) for a, b in zip(self.arm, f["arm"])) > 0.5:
            raise SimFault(self.fault or f"the recorded pose was not reached ({off:.3f} m)")

    def place(self, pos, yaw):
        """Put the robot somewhere at once. Only for measurements (run R1), never in an episode."""
        self.jump = (tuple(map(float, pos)), float(yaw))

    def arm_world(self):
        return [tuple(self.pos + self.R @ np.array([x, 0.0, z])) for x, z in arm_fk(self.arm)]

    def yaw(self):
        return math.degrees(math.atan2(self.R[1, 0], self.R[0, 0])) % 360

    def state(self):
        return RobotState(self.t, (float(self.pos[0]), float(self.pos[1]), float(-self.pos[2])), self.yaw(), tuple(map(float, self.vel)),
                          tuple((float(x), float(y), float(-z)) for x, y, z in self.arm_world()), self.torque, self.tether.length, arm_deg=tuple(map(float, self.arm)), hand_force_n=self.hand)

    def joints_now(self):
        return {"arm": tuple(self.arm), "wrist": self.wrist, "jaw": self.jaw, "R": self.R}

    def divers(self):
        return [diver_at(d, self.t) for d in self.case.get("divers") or []]

    def valves(self):
        return {k: a / 90.0 for k, a in self.angle.items()}

    def measures(self):
        return {"thrust": float(np.abs(self.thrust).max()), "hit_n": self.hit, "arm_dps": max(map(abs, [*self.arm_w, self.wrist_w])),
                "touching": self.touching}

    def picture(self, name):
        """Clear picture and distance along each ray, straight from Gazebo."""
        cam = cameras.CAMERAS[name]
        shape = (cam["height"], cam["width"])
        rgb = np.frombuffer(self._wait(name).data, np.uint8).reshape(*shape, 3) / 255.0
        depth = np.frombuffer(self._wait(name + "_depth").data, np.float32).reshape(shape)
        return rgb, depth / cameras.pixel_rays(cam)[..., 0]

    def image(self, name):
        return murk(*self.picture(name), self.visibility, self.rng)

    def scan(self):
        """Ranges and echo strengths [ROWS, BEAMS], column 0 = leftmost, row 0 = lowest."""
        m = self._wait("sonar")
        shape = (sonar.ROWS, sonar.BEAMS)
        return np.array(m.ranges).reshape(shape)[:, ::-1], np.array(m.intensities).reshape(shape)[:, ::-1] / 100.0

    def echo(self):
        return sonar.picture(*self.scan(), self.rng)

    def tether_nodes(self):
        return self.tether.nodes()

    def close(self):
        self.tether.close()
        os.unlink(self.file.name)
