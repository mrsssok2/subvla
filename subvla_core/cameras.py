"""Where the cameras and the sonar sit on the robot, and which way every pixel looks. Camera frame: x forward, y left, z up."""
import functools
import math

import numpy as np

from subvla_core import sonar
from subvla_core.rov import arm_fk, rot

FRONT = {"width": 256, "height": 192, "hfov": math.radians(85), "at": (0.28, 0.0, 0.16), "pitch": math.radians(38)}
# On the hand, in front of the tool, looking along it. Moves with the arm but does not roll with the wrist.
HAND = {"width": 192, "height": 192, "hfov": math.radians(80), "on_hand": (0.0, 0.0, 0.07), "pitch": math.radians(-14)}
CAMERAS = {"front": FRONT, "hand": HAND}


def pixel_rays(cam):
    return _rays(cam["width"], cam["height"], cam["hfov"])


@functools.lru_cache
def _rays(w, h, hfov):
    """Unit directions [height, width, 3] in the camera frame."""
    f = w / 2 / math.tan(hfov / 2)
    u, v = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    d = np.stack([np.ones_like(u), -(u - w / 2) / f, -(v - h / 2) / f], -1)
    return d / np.linalg.norm(d, axis=-1, keepdims=True)


@functools.lru_cache
def sonar_rays():
    up = np.linspace(-sonar.V_FOV / 2, sonar.V_FOV / 2, sonar.ROWS)
    b, e = np.meshgrid(sonar.ANGLES, up)
    return np.stack([np.cos(e) * np.cos(b), np.cos(e) * np.sin(b), np.sin(e)], -1)


def hand_pose(arm_q):
    """Wrist joint position and hand rotation in the body frame."""
    (_, _), (x, z), _ = arm_fk(arm_q)
    return np.array([x, 0.0, z]), rot(0, -math.radians(sum(arm_q)), 0)


def camera_pose(name, pos, R, arm_q):
    """World position and rotation of a camera (or "sonar")."""
    if name == "sonar":
        return pos + R @ np.array(sonar.MOUNT), R @ rot(0, -sonar.TILT, 0)
    cam = CAMERAS[name]
    if name == "front":
        return pos + R @ np.array(cam["at"]), R @ rot(0, cam["pitch"], 0)
    wrist, H = hand_pose(arm_q)
    return pos + R @ (wrist + H @ np.array(cam["on_hand"])), R @ H @ rot(0, cam["pitch"], 0)

