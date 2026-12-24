"""The world of one exam-style case as simple solids. The only source of geometry: both the Gazebo world (sdf.py) and the offline
simulator (toy_sim.py) are made from this list, so they cannot differ.

Echo strengths for the sonar are ASSUMED: gas bubbles echo most, then the valve handle, the flange, the pipe, the seabed.
"""
import math
from dataclasses import dataclass

from subvla_core.heldout_check import at, segs

SEABED = 12.0
FRICTION_NM = {"normal": 0.15, "stiff": 0.38, "stuck": 3.0}         # ASSUMED; the wrist may use 0.54 of its 0.6 N m
VALVE_TOP = 0.10                                                    # parts stick out this far from the pipe (config/checker.yaml)
BLADE = (0.12, 0.012, 0.05)                                         # valve handle: length, thickness, height
COLOR = {"seabed": (0.30, 0.32, 0.30), "pipe": (0.22, 0.24, 0.26), "valve": (0.95, 0.80, 0.05), "flange": (0.85, 0.12, 0.08),
         "bubble": (0.95, 0.95, 0.95), "plate": (0.92, 0.92, 0.92), "ink": (0.02, 0.02, 0.02), "post": (0.35, 0.28, 0.22),
         "diver": (0.10, 0.10, 0.35)}
ECHO = {"seabed": 0.05, "pipe": 0.2, "valve": 0.7, "flange": 0.45, "bubble": 1.0, "plate": 0.1, "ink": 0.1, "post": 0.25, "diver": 0.5}
SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg",
            "9": "abcdfg"}
DIGIT = (0.10, 0.18, 0.025)                                         # width, height, stroke of a painted digit
PLATE = (0.26, 0.18)                                                # length along the digit's height, width
PLATE_SIDE = 0.20                                                   # distance of the plate's middle from the pipe's middle, beyond the radius


@dataclass(frozen=True)
class Solid:
    name: str
    shape: str                      # box (length, width, height), cyl (radius, length) along `yaw` or upright, ball (radius)
    size: tuple
    pos: tuple                      # x, y, z up
    yaw: float = 0.0                # radians
    kind: str = "pipe"
    upright: bool = False           # cylinders only
    solid: bool = True              # can be touched
    moves: str | None = None        # valve name for handles, "diver0" for divers


def heading(points, along):
    """Direction of the pipe (radians) at a distance from its first point."""
    left = along
    for a, b in segs(points):
        n = math.dist(a, b)
        if left <= n + 1e-9:
            return math.atan2(b[1] - a[1], b[0] - a[0])
        left -= n
    return math.atan2(b[1] - a[1], b[0] - a[0])


def valve_xyz(pipe, part):
    """Middle of the valve handle: x, y, z up."""
    return (*at(pipe["points"], part["along_m"]), -pipe["depth_m"] + pipe["diameter_m"] / 2 + VALVE_TOP - BLADE[2] / 2)


def digit_boxes(digit):
    """Strokes of a painted digit: (x, y, length x, length y), y up on the digit, middle at 0, 0."""
    w, h, s = DIGIT
    at_ = {"a": (0, h / 2, w, s), "g": (0, 0, w, s), "d": (0, -h / 2, w, s), "b": (w / 2, h / 4, s, h / 2), "f": (-w / 2, h / 4, s, h / 2),
           "c": (w / 2, -h / 4, s, h / 2), "e": (-w / 2, -h / 4, s, h / 2)}
    return [at_[k] for k in SEGMENTS[digit]]


def plate_frame(pipe, along):
    """Where a part's number plate lies: middle (x, y, z up) and the direction (radians) in which the digit's top points."""
    yaw = heading(pipe["points"], along)
    x, y = at(pipe["points"], along)
    side = pipe["diameter_m"] / 2 + PLATE_SIDE
    return (x - side * math.sin(yaw), y + side * math.cos(yaw), -pipe["depth_m"] + pipe["diameter_m"] / 2), yaw


def solids(case):
    out = [Solid("seabed", "box", (60, 60, 1.0), (0, 0, -SEABED - 0.5), kind="seabed")]
    for p in case["pipelines"]:
        r, z = p["diameter_m"] / 2, -p["depth_m"]
        for i, (a, b) in enumerate(segs(p["points"])):
            n, yaw = math.dist(a, b), math.atan2(b[1] - a[1], b[0] - a[0])
            out.append(Solid(f"pipe_{p['name']}_{i}", "cyl", (r, n), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z), yaw, "pipe"))
        for i, c in enumerate(p["points"][1:-1]):
            out.append(Solid(f"elbow_{p['name']}_{i}", "ball", (r,), (*c, z), kind="pipe"))
        for q in p["parts"]:
            yaw, (x, y) = heading(p["points"], q["along_m"]), at(p["points"], q["along_m"])
            if q["type"] == "valve":
                vx, vy, vz = valve_xyz(p, q)
                out.append(Solid(f"stem_{q['name']}", "cyl", (0.02, 0.05), (x, y, z + r + 0.025), kind="valve", upright=True))
                turned = yaw - (math.pi / 2 if q["state"] == "closed" else 0.0)
                out.append(Solid(f"handle_{q['name']}", "box", BLADE, (vx, vy, vz), turned, "valve", moves=q["name"]))
            else:
                out.append(Solid(f"flange_{q['name']}", "cyl", (r + 0.08, 0.06), (x, y, z), yaw, "flange"))
                if q["leaking"]:
                    for k in range(16):
                        a = 2.4 * k
                        out.append(Solid(f"bubble_{q['name']}_{k}", "ball", (0.025 + 0.002 * k,),
                                         (x + 0.03 * math.cos(a), y + 0.03 * math.sin(a), z + r + 0.12 + 0.1 * k), kind="bubble", solid=False))
            (px, py, pz), up = plate_frame(p, q["along_m"])
            out.append(Solid(f"plate_{q['name']}", "box", (PLATE[0], PLATE[1], 0.01), (px, py, pz), up, "plate", solid=False))
            c, s = math.cos(up), math.sin(up)
            for k, (dx, dy, lx, ly) in enumerate(digit_boxes(q["name"][-1])):
                # on the plate: the digit's "up" is along the pipe, its "right" is to the pipe's right
                out.append(Solid(f"ink_{q['name']}_{k}", "box", (ly, lx, 0.004), (px + c * dy + s * dx, py + s * dy - c * dx, pz + 0.007), up,
                                 "ink", solid=False))
    for i, p in enumerate(case.get("posts", [])):
        h = SEABED - p["top_depth_m"]
        out.append(Solid(f"post_{i}", "cyl", (p["diameter_m"] / 2, h), (*p["position"], -SEABED + h / 2), kind="post", upright=True))
    for i, d in enumerate(case.get("divers") or []):
        x, y, depth = diver_at(d, 0.0)[0]
        out.append(Solid(f"diver_{i}", "ball", (0.3,), (x, y, -depth), kind="diver", moves=f"diver{i}"))
    return out


def diver_at(d, t):
    """Position (x, y, depth) and world velocity of a diver at time t, for both kinds of case."""
    if "path" not in d:
        (x, y), (vx, vy) = d["position"], d["velocity_mps"]
        return (x + vx * t, y + vy * t, d["depth_m"]), (vx, vy, 0.0)
    path, walk = d["path"], d["speed_mps"] * t
    total = sum(math.dist(a, b) for a, b in segs(path)) if len(path) > 1 else 0.0
    x, y = at(path, min(walk, total)) if len(path) > 1 else path[0]
    if walk >= total or total == 0:
        return (x, y, d["depth_m"]), (0.0, 0.0, 0.0)
    a = heading(path, walk)
    return (x, y, d["depth_m"]), (d["speed_mps"] * math.cos(a), d["speed_mps"] * math.sin(a), 0.0)


def current_vec(c):
    a = math.radians(c["toward_deg"])
    return (c["speed_mps"] * math.cos(a), c["speed_mps"] * math.sin(a), 0.0)
