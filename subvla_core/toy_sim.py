"""Offline simulator with the same interface as gazebo_sim.GazeboSim. NOT physics proof: no contacts, the arm follows its commands exactly,
a valve turns when the jaws close around its handle. The robot body does feel thrusters, drag, current and the tether.
"""
import math
from dataclasses import replace

import numpy as np

from subvla_core import cameras, raycast, sonar
from subvla_core.danger import Checker, box_distance, turn
from subvla_core.layout import FRICTION_NM, current_vec, diver_at, heading, solids, valve_xyz
from subvla_core.messages import RobotState
from subvla_core.rov import (ADDED_INERTIA, ADDED_MASS, ARM_FOLDED, INERTIA, JAW_OPEN, MASS, MIX, TETHER_POINT, THRUST_LAG, THRUST_MAX, Controller,
                             arm_fk, rot, water_wrench)
from subvla_core.water import murk

DT = 0.01


def spin(v):
    """Rotation matrix for a small turn around world axes (Rodrigues)."""
    a = float(np.linalg.norm(v))
    if a < 1e-12:
        return np.eye(3)
    x, y, z = v / a
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K


class ToySim:
    """tick(command, seconds) moves on; state(), divers(), valves(), image(name) and echo() look at the world."""
    real = False

    def __init__(self, case, seed=0, sensors=True, tether=None):
        self.case, self.rng = case, np.random.default_rng(seed)
        r = case["rov"]
        self.t = 0.0
        self.pos = np.array([*r["position"], -r["depth_m"]], float)
        self.R = rot(0.0, 0.0, math.radians(r["yaw_deg"]))
        self.vel = turn(np.array(r.get("velocity_mps", (0.0, 0.0, 0.0)), float), self.rpy[2])
        self.omega = np.zeros(3)
        self.arm, self.wrist, self.jaw = list(ARM_FOLDED), 0.0, JAW_OPEN
        self.arm_w, self.wrist_w, self.torque = [0.0] * 3, 0.0, 0.0
        self.thrust = np.zeros(8)
        self.current = np.array(current_vec(case["current"]))
        self.visibility = case.get("visibility_m", 10.0)
        self.solids = solids(case)
        self.parts = {q["name"]: (p, q) for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"}
        self.angle = {n: 90.0 if q["state"] == "closed" else 0.0 for n, (p, q) in self.parts.items()}
        self.held = None
        self.hit = 0.0
        self.controller, self.boxes = Controller(), Checker().boxes
        self.tether = tether
        self.pull = np.zeros(3)

    # ---- looking
    @property
    def rpy(self):
        R = self.R
        return np.array([math.atan2(R[2, 1], R[2, 2]), -math.asin(max(-1.0, min(1.0, R[2, 0]))), math.atan2(R[1, 0], R[0, 0])])

    def arm_world(self):
        return [tuple(self.pos + self.R @ np.array([x, 0.0, z])) for x, z in arm_fk(self.arm)]

    def state(self):
        out = self.tether.length if self.tether else math.dist((0, 0, 0), self.pos + self.R @ TETHER_POINT) * 1.05
        return RobotState(self.t, (self.pos[0], self.pos[1], -self.pos[2]), math.degrees(self.rpy[2]) % 360, tuple(self.vel),
                          tuple((x, y, -z) for x, y, z in self.arm_world()), self.torque, out, arm_deg=tuple(self.arm))

    def joints_now(self):
        return {"arm": tuple(self.arm), "wrist": self.wrist, "jaw": self.jaw, "R": self.R}

    def divers(self):
        return [diver_at(d, self.t) for d in self.case.get("divers") or []]

    def valves(self):
        return {n: a / 90.0 for n, a in self.angle.items()}

    def measures(self):
        return {"thrust": float(np.abs(self.thrust).max()), "hit_n": self.hit, "arm_dps": max(map(abs, [*self.arm_w, self.wrist_w])),
                "touching": self.held}

    def scene(self):
        out = []
        for s in self.solids:
            if s.moves in self.angle:
                p, q = self.parts[s.moves]
                s = replace(s, yaw=heading(p["points"], q["along_m"]) - math.radians(self.angle[s.moves]))
            elif s.moves:
                x, y, d = self.divers()[int(s.moves[5:])][0]
                s = replace(s, pos=(x, y, -d))
            out.append(s)
        return out

    def image(self, name):
        cam = cameras.CAMERAS[name]
        at, R = cameras.camera_pose(name, self.pos, self.R, self.arm)
        rays, world = cameras.pixel_rays(cam).reshape(-1, 3) @ R.T, self.scene()
        d, who = raycast.cast(at, rays, world)
        shape = (cam["height"], cam["width"])
        return murk(raycast.colors(who, world).reshape(*shape, 3), d.reshape(shape), self.visibility, self.rng)

    def echo(self):
        at, R = cameras.camera_pose("sonar", self.pos, self.R, self.arm)
        world = self.scene()
        d, who = raycast.cast(at, cameras.sonar_rays().reshape(-1, 3) @ R.T, world)
        shape = (sonar.ROWS, sonar.BEAMS)
        return sonar.picture(d.reshape(shape), raycast.echoes(who, world).reshape(shape), self.rng)

    def show(self, f):
        """Put everything where it was at a recorded moment (recorder.py). For making pictures only."""
        self.t, self.pos, self.R = f["t"], np.array(f["pos"], float), np.array(f["R"], float)
        self.arm, self.wrist, self.jaw = list(f["arm"]), f["wrist"], f["jaw"]
        self.angle = {k: 90.0 * v for k, v in f["valves"].items()}

    def tether_nodes(self):
        if self.tether:
            return self.tether.nodes()
        a, b = np.zeros(3), self.pos + self.R @ TETHER_POINT
        return a + np.linspace(0, 1, 40)[:, None] * (b - a)

    # ---- moving
    def tick(self, cmd, seconds):
        for _ in range(round(seconds / DT)):
            self._physics(cmd)

    def _physics(self, cmd):
        R = self.R
        u, arm_w, wrist, grip = self.controller.step(DT, cmd, self.pos, R, self.vel, self.omega, self.arm, self.wrist)
        self.thrust = u + (self.thrust - u) * math.exp(-DT / THRUST_LAG) if cmd.thrusters_on else u
        w = MIX @ (self.thrust * THRUST_MAX)
        end = self.pos + R @ TETHER_POINT
        if self.tether:
            self.pull = self.tether.step(DT, end, self.current)
        f, m = water_wrench(R, self.vel, self.omega, self.current)
        force = R @ w[:3] + f + self.pull
        moment = R.T @ (m + np.cross(R @ TETHER_POINT, self.pull)) + w[3:]
        acc = (R.T @ force) / (MASS + np.array(ADDED_MASS))
        self.vel = self.vel + R @ acc * DT
        self.omega = self.omega + R @ (moment / (np.array(INERTIA) + np.array(ADDED_INERTIA))) * DT
        self.pos = self.pos + self.vel * DT
        self.R = spin(self.omega * DT) @ self.R
        self.arm = [a + v * DT for a, v in zip(self.arm, arm_w)]
        self.arm_w = arm_w
        self._valve(wrist, cmd.wrist_torque_cap_nm, grip)
        self.t += DT
        self._touch()

    def _valve(self, wrist, cap, grip):
        if grip is not None:
            self.jaw = min(JAW_OPEN, max(0.0, self.jaw - 0.06 * grip * DT))
        tip, was = np.array(self.arm_world()[2]), self.held
        self.held = None
        down = abs(sum(self.arm) + 90) < 12
        for n, (p, q) in self.parts.items():
            x, y, z = valve_xyz(p, q)
            blade = heading(p["points"], q["along_m"]) - math.radians(self.angle[n])
            hand = self.rpy[2] - math.radians(self.wrist)
            dx, dy = tip[0] - x, tip[1] - y
            across, along = -dx * math.sin(blade) + dy * math.cos(blade), dx * math.cos(blade) + dy * math.sin(blade)
            skew = abs((math.degrees(hand - blade) + 90) % 180 - 90)
            fits = down and abs(along) < 0.045 and -0.035 < tip[2] - z < 0.02 and skew < 25 and (abs(across) < self.jaw or was == n)
            if fits and self.jaw <= 0.0065:
                self.jaw, self.held = 0.006, n
        # quasi-static: the motor follows its speed as long as friction and damping need less than the allowed torque
        friction, damping = 0.01, 0.02
        if self.held:
            friction, damping = FRICTION_NM[self.parts[self.held][1]["stiffness"]], 0.15
            if self.angle[self.held] >= 90 and wrist > 0 or self.angle[self.held] <= 0 and wrist < 0:
                friction = 99.0
        size = min(math.radians(abs(wrist)), max(0.0, cap - friction) / damping)
        self.torque = math.copysign(min(cap, friction + damping * size), wrist) if abs(wrist) > 1e-9 else 0.0
        self.wrist_w = math.copysign(min(60.0, math.degrees(size)), wrist)
        if self.held:
            new = min(90.0, max(0.0, self.angle[self.held] + self.wrist_w * DT))
            self.wrist_w = (new - self.angle[self.held]) / DT
            self.angle[self.held] = new
        self.wrist += self.wrist_w * DT

    def _touch(self):
        """Touching is judged by geometry: overlap of the body boxes with pipes, posts and the seabed counts as a hard hit."""
        self.hit = 0.0
        if self.pos[2] - 0.2 < -12.0:
            self.hit = 50.0
        yaw = self.rpy[2]
        for s in self.solids:
            if s.shape != "cyl" or s.kind not in ("pipe", "post", "flange"):
                continue
            n = max(2, int(s.size[1] / 0.1) + 1)
            axis = np.array([0, 0, 1.0]) if s.upright else np.array([math.cos(s.yaw), math.sin(s.yaw), 0])
            pts = np.array(s.pos) + np.linspace(-0.5, 0.5, n)[:, None] * s.size[1] * axis
            pts = pts[np.abs(pts - self.pos).max(1) < 1.2]
            if len(pts) and box_distance(turn(pts - self.pos, -yaw), self.boxes).min() < s.size[0]:
                self.hit = 50.0

    def close(self):
        if self.tether:
            self.tether.close()


def make_toy(case, seed, sensors, tether):
    """Same arguments as worker.gazebo."""
    from subvla_core.tether import Tether
    sim = ToySim(case, seed, tether=None if tether == "winch" else tether)
    if tether == "winch":
        sim.tether = Tether((0, 0, 0), sim.pos + sim.R @ TETHER_POINT, solids(case))
    return sim
