"""What the VLA sees and says. The ONLY place for this: recorder, converter, training and flying all use it, so they cannot drift apart.

Inputs: front camera, hand camera, sonar picture, a short text ("close valve 3") and STATE. Everything in STATE is known to the real robot
too: its own motion and joints, the site map (which can be wrong), and the divers' beacons. Never the simulator's truth.
Outputs: ACTION, one row per frame.
"""
import math

import numpy as np

from subvla_core import sonar
from subvla_core.heldout_check import at, segs
from subvla_core.language import nearest_pipe
from subvla_core.messages import Command
from subvla_core.rov import ARM_FOLDED, JAW_OPEN

STATE = ["speed_forward", "speed_left", "speed_up",                     # m/s, body
         "goal_forward", "goal_left", "goal_up", "along_cos", "along_sin",      # next place from the map, and the pipe's direction there
         "arm_1", "arm_2", "arm_3", "wrist", "jaw", "torque", "tilt_x", "tilt_y",          # jaw: 1 = open
         "covered",                                                     # share of the pipe flown along
         "turned",                                                      # turn made with something between the closed jaws, 1 = 90 degrees
         "still",                                                       # seconds without moving, up to 5
         "diver_forward", "diver_left", "diver_up"]                     # direction to the nearest diver, 0 = none within 6 m, 1 = touching
ACTION = ["forward", "left", "up", "turn", "arm_1", "arm_2", "arm_3", "wrist", "grip", "done", "ask", "point_forward", "point_left"]
# arm_*: where the joints should go (degrees). wrist: speed. point_*: where the target really is, from the robot (m), used to report a leak.
IMAGES = {"front": "observation.images.camera1", "hand": "observation.images.camera2", "sonar": "observation.images.camera3"}
SHAPES = {"front": (192, 256, 3), "hand": (192, 192, 3), "sonar": (200, 256, 3)}
SONAR_M = 5.0                                   # the picture shows the first 5 m, twice as tall
CARROT = 1.0                                    # the goal on a pipe stays this far ahead
SOMETHING = 0.0035                              # as pilot.SOMETHING
JAW_HOLDS = (SOMETHING, 0.02)                   # closed jaws this far apart (m, each): something is between them
# Flag vla_steady_still, only at a valve and with the arm folded. Measured with the trained model: it flies on at 1 to 2.5 s, waits at 0, asks from 3 s.
STEADY_SPEED = 0.15                             # m/s: only faster than this is "flying again". Creeping is not: it set the counter to 0 and the model stopped
STEADY_MOVE = 0.15                              # m: this far from the last place, the wait below starts anew
STEADY_SHOW, STEADY_WAIT = 2.0, 8.0             # s: shows at most this, but after this long in one place the true time, so that the model can ask
TEXT = {"follow_pipeline": "follow pipeline {}", "find_leak": "find the leak on pipeline {}", "close_valve": "close valve {}"}


def text_of(skill, target):
    return TEXT[skill].format(target)


def body(v, yaw_deg):
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return np.array([c * v[0] + s * v[1], -s * v[0] + c * v[1], *v[2:]])


def world(v, yaw_deg):
    return body(v, -yaw_deg)


def pictures(images):
    """Raw camera and sonar pictures (0..1) to what the model gets: uint8 [h, w, 3]. A missing picture is black."""
    out = {}
    for name, shape in SHAPES.items():
        img = images.get(name)
        if img is None:
            out[name] = np.zeros(shape, np.uint8)
            continue
        if name == "sonar":                     # far at the top, near at the bottom, like looking ahead
            img = np.repeat(np.repeat(img[: round(SONAR_M / sonar.BIN)], 2, 0)[::-1, :, None], 3, 2)
        out[name] = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
        if out[name].shape != shape:
            raise ValueError(f"{name}: picture {out[name].shape}, expected {shape}")
    return out


class Tracker:
    """Follows one step (skill, target) from map and own motion only. One update per control tick."""
    def __init__(self, site_map, skill, target, steady=False):
        """steady: flag vla_steady_still. Never for recording."""
        self.skill, self.target = skill, target
        self.steady, self.stopped_at, self.placed_at, self.steady_since = steady and skill == "close_valve", None, None, None
        name = nearest_pipe(site_map, target) if skill == "close_valve" else target
        self.pipe = next(p for p in site_map["pipelines"] if p["name"] == name)
        pts = [tuple(p) for p in self.pipe["points"]]
        self.length = sum(math.dist(a, b) for a, b in segs(pts))
        self.spot = tuple(site_map["parts"][target]["position"]) if skill == "close_valve" else None
        self.points, self.s, self.started = pts, 0.0, False
        self.t0 = self.last = None
        self.still_since, self.turned, self.wrist = None, 0.0, None

    def update(self, state, joints):
        t, pos = state.t, state.pos
        if self.t0 is None:
            self.t0 = self.still_since = t
            if math.dist(self.points[-1], pos[:2]) < math.dist(self.points[0], pos[:2]):
                self.points = self.points[::-1]
        if math.hypot(*state.vel) > 0.05 or max(abs(a - b) for a, b in zip(joints["arm"], self.last or joints["arm"])) > 0.2:
            self.still_since = t
        self.last = joints["arm"]
        if self.steady:
            self._steady(t, pos, math.hypot(*state.vel), joints["arm"])
        if self.wrist is not None and JAW_HOLDS[0] < joints["jaw"] < JAW_HOLDS[1]:
            self.turned = max(0.0, self.turned + joints["wrist"] - self.wrist)
        self.wrist = joints["wrist"]
        self.time = t - self.t0
        if self.spot is None:
            if not self.started and math.dist(self.points[0], pos[:2]) < 0.6 and self._near(pos):
                self.started = True
            if self.started and self._near(pos):
                here = self._project(pos[:2], self.s, self.s + 1.5)
                self.s = max(self.s, here)

    def _steady(self, t, pos, speed, arm):
        """Since when the robot is slow, and since when in one place, however much it shakes there. None: it flies, or the arm is out."""
        if max(abs(a - b) for a, b in zip(arm, ARM_FOLDED)) > 8 or speed > STEADY_SPEED:
            self.stopped_at = self.steady_since = None
            return
        if self.steady_since is None:
            self.steady_since = t
        if self.stopped_at is None or math.dist(pos, self.stopped_at) > STEADY_MOVE:
            self.stopped_at, self.placed_at = pos, t

    def still(self, t):
        """Seconds without moving, as the model sees it."""
        real = t - self.still_since
        if self.steady_since is None:
            return min(5.0, real)
        if t - self.placed_at > STEADY_WAIT:
            return 5.0
        return min(STEADY_SHOW, max(real, t - self.steady_since))

    def _near(self, pos):
        return abs(self.pipe["depth_m"] - pos[2]) < 1.8

    def _project(self, xy, lo, hi):
        """Place along the pipe closest to xy, looked for only between lo and hi, so a bend cannot be cut."""
        s = np.arange(lo, min(hi, self.length) + 0.02, 0.05).clip(0, self.length)
        return float(s[np.argmin([math.dist(at(self.points, q), xy) for q in s])])

    @property
    def covered(self):
        return self.s / self.length

    def goal(self):
        """(x, y, depth) and the pipe's direction there (radians)."""
        if self.spot is not None:
            best = min(np.arange(0, self.length + 0.05, 0.1), key=lambda q: math.dist(at(self.points, min(q, self.length)), self.spot))
            return (*self.spot, self.pipe["depth_m"]), self._heading(best)
        s = min(self.length, self.s + CARROT) if self.started else 0.0
        return (*at(self.points, s), self.pipe["depth_m"]), self._heading(s)

    def _heading(self, s):
        for a, b in segs(self.points):
            if s <= math.dist(a, b) + 1e-9:
                break
            s -= math.dist(a, b)
        return math.atan2(b[1] - a[1], b[0] - a[0])

    def vector(self, state, joints, divers):
        yaw = state.yaw_deg
        g, along = self.goal()
        to = body((g[0] - state.pos[0], g[1] - state.pos[1], state.pos[2] - g[2]), yaw)
        a = along - math.radians(yaw)
        if self.spot is not None and math.cos(a) < 0:           # a line has two directions: for a valve take the one in front
            a += math.pi
        near = np.zeros(3)
        if divers:
            d = min((np.array([d.pos[0] - state.pos[0], d.pos[1] - state.pos[1], state.pos[2] - d.pos[2]]) for d in divers), key=np.linalg.norm)
            gap = float(np.linalg.norm(d))
            near = body(d / max(gap, 1e-6), yaw) * max(0.0, 1 - gap / 6)
        out = np.array([*body(state.vel, yaw), *np.clip(to, -8, 8), math.cos(a), math.sin(a), *joints["arm"], joints["wrist"], joints["jaw"] / JAW_OPEN,
                        state.wrist_torque_nm, joints["R"][2, 0], joints["R"][2, 1], self.covered, self.turned / 90.0,
                        self.still(state.t), *near], np.float32)
        if out.shape != (len(STATE),) or not np.isfinite(out).all():
            raise ValueError("state is not finite")
        return out


def action_row(command, arm_goal, done, ask, point):
    """Teacher's command to a label. point: (forward, left) of the real target."""
    out = np.array([*command.vel, command.turn_dps, *arm_goal, command.wrist_dps, command.grip, float(done), float(ask), *np.clip(point, -5, 5)],
                   np.float32)
    if out.shape != (len(ACTION),) or not np.isfinite(out).all():
        raise ValueError("action is not finite")
    return out


def to_command(row, t, arm_now):
    """Model output to a command. The safety layer still limits everything; this only keeps the command well formed."""
    vel = np.clip(row[0:3], -0.5, 0.5)
    arm = tuple(max(-30.0, min(30.0, 3.0 * float(g - q))) if abs(g - q) > 0.5 else 0.0 for g, q in zip(row[4:7], arm_now))
    return Command(t, tuple(map(float, vel)), float(np.clip(row[3], -45, 45)), arm, float(np.clip(row[7], -60, 60)), float(np.clip(row[8], -1, 1)))


# ---- training only: pictures are stored clean; noise and missing sensors are added when a sample is read, new every time
def add_noise(name, img, rng):
    """img: float [h, w, 3] in 0..1, stored without noise. Same formulas as water.murk and sonar.picture."""
    from subvla_core import water
    if name != "sonar":
        return np.clip(img + rng.normal(0, water.NOISE, img.shape), 0, 1).astype(np.float32)
    small = img[::-2, :, 0]                                     # back to one value per cell, near first
    r = (np.arange(small.shape[0]) + 0.5) * sonar.BIN
    small = small * rng.gamma(4.0, 0.25, small.shape) + np.abs(rng.normal(0, sonar.NOISE * (1 + r / 5)[:, None], small.shape))
    return np.repeat(np.repeat(np.clip(small, 0, 1)[:, :, None], 2, 0)[::-1], 3, 2).astype(np.float32)


def drop_sensors(images, cfg, rng, camera_only=False):
    """images: {front, hand, sonar} float arrays. Returns (images, what was dropped). Never both."""
    u = rng.random()
    camera = not camera_only and u < cfg["camera"]
    gone = ("front", "hand") if camera else ("sonar",) if camera_only or u < cfg["camera"] + cfg["sonar"] else ()
    return {k: np.zeros_like(v) if k in gone else v for k, v in images.items()}, gone


