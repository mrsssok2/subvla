"""Turns a recorded demonstration into a job for Unity (unity/Assets/Editor/Render.cs). Everything is worked out here, so it can be tested
without Unity: places in Unity's axes, sizes, colours, light, and the random look of each demonstration.

The water is exactly the exam's (water.py). Random are only things that also differ in real water: light, moving light net, dirt, small colour
changes and drifting particles. The sonar picture always comes from Gazebo; Unity makes only the two camera pictures.
Axes: ours x forward/east, y left/north, z up (right-handed); Unity x right, y up, z forward (left-handed): (x, y, z) -> (-y, z, x).
"""
import hashlib
import math

import numpy as np

from subvla_core import cameras
from subvla_core.layout import COLOR, diver_at, heading, solids
from subvla_core.rov import HULL, JAW_OPEN, L1, L2, SHOULDER, rot
from subvla_core.sdf import JAW, JAW_X, TOOL_X
from subvla_core.water import FACTOR, WATER

VERSION = 1
BLUE, GREY, DARK = (0.1, 0.35, 0.75), (0.75, 0.75, 0.78), (0.08, 0.08, 0.1)       # as in sdf.py
UP = np.array([0.0, 0.0, 1.0])
# How Gazebo lights a surface: shown = curve(colour * (ambient + diffuse * facing the light)). Measured on the R1 pictures (docs/unity.md).
GAZEBO = {"sun": (0.195, -0.098, 0.976), "ambient": 0.223, "diffuse": 0.484}


def axes(v):
    return [-v[1], v[2], v[0]]


def nums(v):
    return [round(float(x), 5) for x in v]


def pose(pos, forward, up):
    """9 numbers: position, forward and up in Unity's axes."""
    return nums([*axes(pos), *axes(forward), *axes(up)])


def turned(pos, R):
    return pose(pos, R[:, 0], R[:, 2])


# ---- things
def thing(shape, size, rgb, at=()):
    """size: box (length, width, height), cyl (radius, length), ball (radius)."""
    if shape == "box":
        scale = (size[1], size[2], size[0])
    elif shape == "cyl":                        # Unity's cylinder: radius 0.5, 2 high, along its own up
        scale = (2 * size[0], size[1] / 2, 2 * size[0])
    else:
        scale = (2 * size[0],) * 3
    metres = scale if shape != "cyl" else (scale[0], size[1] / 2, scale[2])
    return {"shape": shape, "scale": nums(scale), "size": nums(metres), "rgb": nums(rgb), "pose": list(at)}


def solid_pose(s):
    R = rot(0, 0, s.yaw)
    if s.shape == "cyl" and not s.upright:      # its axis is the pipe's direction
        return pose(s.pos, UP, R[:, 0])
    return turned(s.pos, R)


def robot(f=None):
    """[(size, colour, pose)] of the robot's boxes, as in sdf.py. f None: folded at the origin, for sizes and colours only."""
    pos, R, arm, wrist, jaw = (np.zeros(3), np.eye(3), (0, 0, 0), 0.0, JAW_OPEN) if f is None else (np.array(f["pos"]), np.array(f["R"]), f["arm"], f["wrist"], f["jaw"])
    out, at, a = [(HULL, BLUE, turned(pos, R))], np.array([SHOULDER[0], 0.0, SHOULDER[1]]), 0.0
    for q, size, reach in zip(arm, ((L1, 0.05, 0.05), (L2, 0.045, 0.045), (0.045, 0.05, 0.05)), (L1, L2, TOOL_X)):
        a += math.radians(q)
        H = rot(0, -a, 0)
        out.append((size, GREY, turned(pos + R @ (at + H @ [size[0] / 2, 0, 0]), R @ H)))
        at = at + H @ [reach, 0, 0]
    T = H @ rot(math.radians(wrist), 0, 0)
    out.append(((0.026, 0.05, 0.05), GREY, turned(pos + R @ (at + T @ [0.013, 0, 0]), R @ T)))
    for y in (1, -1):
        out.append((JAW, DARK, turned(pos + R @ (at + T @ [JAW_X + JAW[0] / 2, y * (jaw + JAW[1] / 2), 0]), R @ T)))
    return out


# ---- the look
def look(seed, plain=False):
    """plain: flat colours like the offline ray-caster, or "gazebo": Gazebo's light. Both for the comparison of pictures."""
    if plain:
        return {**({"sun": [0, 0, 1], "ambient": 1.0, "diffuse": 0.0} if plain != "gazebo" else GAZEBO), "dirt": 0.0, "dirt_scale": 1.0, "net": 0.0, "net_scale": 1.0, "net_speed": 0.0, "tint": {}, "particles": 0}
    r = np.random.default_rng([seed, 11])
    tilt, turn = math.radians(r.uniform(0, 35)), r.uniform(0, 2 * math.pi)
    tint = {k: (r.uniform(0.92, 1.08) * r.uniform(0.95, 1.05, 3) if k in ("plate", "ink", "bubble") else r.uniform(0.8, 1.2) * r.uniform(0.92, 1.08, 3)) for k in COLOR}
    return {"sun": [math.sin(tilt) * math.cos(turn), math.sin(tilt) * math.sin(turn), math.cos(tilt)], "ambient": float(r.uniform(0.12, 0.35)),
            "diffuse": float(r.uniform(0.3, 0.65)), "dirt": float(r.uniform(0, 0.4)), "dirt_scale": float(r.uniform(4, 25)), "net": float(r.uniform(0, 0.7)),
            "net_scale": float(r.uniform(3, 9)), "net_speed": float(r.uniform(0.5, 2)), "tint": tint, "particles": int(r.integers(0, 250))}


def particles(n, frames, seed):
    """Small bright specks in the water, 0.3 to 1.8 m from the path of the robot."""
    r = np.random.default_rng([seed, 12])
    out = []
    for _ in range(n):
        p, d = np.array(frames[int(r.integers(len(frames)))]["pos"]), r.normal(size=3)
        c = float(r.uniform(0.35, 0.8))
        spot = p + d / np.linalg.norm(d) * r.uniform(0.3, 1.8)
        out.append(thing("ball", (float(r.uniform(0.001, 0.004)),), (c, c, 0.9 * c), pose(spot, (1, 0, 0), UP)))
    return out


# ---- the job
def job(demo, name, plain=False, body=True):
    case, frames, k = demo["case"], demo["frames"], look(demo["seed"], plain)
    colour = lambda kind: np.clip(np.array(COLOR[kind]) * k["tint"].get(kind, 1.0), 0, 1) if plain is not True else uncurve(np.array(COLOR[kind]))
    still, moving, movers = [], [], []
    valves = {q["name"]: (p, q) for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"}
    for s in solids(case):
        if s.moves is None:
            still.append(thing(s.shape, s.size, colour(s.kind), solid_pose(s)))
            continue
        moving.append(thing(s.shape, s.size, colour(s.kind)))
        if s.moves in valves:
            p, q = valves[s.moves]
            movers.append(lambda f, s=s, along=heading(p["points"], q["along_m"]): turned(s.pos, rot(0, 0, along - math.radians(90 * f["valves"][s.moves]))))
        else:
            d = case["divers"][int(s.moves[5:])]
            movers.append(lambda f, d=d: turned((*diver_at(d, f["t"])[0][:2], -d["depth_m"]), np.eye(3)))
    still += particles(k["particles"], frames, demo["seed"])
    if body:
        moving += [thing("box", size, rgb) for size, rgb, _ in robot()]
    out = []
    for f in frames:
        pos, R = np.array(f["pos"], float), np.array(f["R"], float)
        eyes = [v for n in ("front", "hand") for v in turned(*cameras.camera_pose(n, pos, R, f["arm"]))]
        out.append({"t": f["t"], "eyes": eyes, "poses": [v for m in movers for v in m(f)] + ([v for *_, p in robot(f) for v in p] if body else [])})
    eye = lambda n, c: {"name": n, "width": c["width"], "height": c["height"], "vfov": round(math.degrees(2 * math.atan(math.tan(c["hfov"] / 2) * c["height"] / c["width"])), 6)}
    return {"version": VERSION, "name": name, "visibility": case["visibility_m"], "water": nums(WATER), "factor": nums(FACTOR), "sun": nums(axes(k["sun"])),
            "light": nums((k["ambient"], k["diffuse"], k["dirt"], k["dirt_scale"])), "net": nums((k["net"], k["net_scale"], k["net_speed"])),
            "cameras": [eye(n, cameras.CAMERAS[n]) for n in ("front", "hand")], "still": still, "moving": moving, "frames": out}


# ---- the same formulas as in Water.cginc, to compare with
def caustic(x, y, t):
    a = np.sin(x + 1.3 * np.sin(0.7 * y + t)) + np.sin(1.1 * y + 1.7 * np.sin(0.6 * x - 0.8 * t)) + np.sin(0.8 * (x + y) + 1.2 * t)
    return (1 - np.abs(a) / 3) ** 4


def _hash(x, y, z):
    m = 0xFFFFFFFF
    h = ((x * 73856093) & m) ^ ((y * 19349663) & m) ^ ((z * 83492791) & m)
    h = ((h ^ (h >> 13)) * 1274126177) & m
    return ((h ^ (h >> 16)) & 65535) / 65535


def noise(x, y, z):
    f = [math.floor(v) for v in (x, y, z)]
    u, v, w = ((q - g) ** 2 * (3 - 2 * (q - g)) for q, g in zip((x, y, z), f))
    mix = lambda a, b, k: a + k * (b - a)
    side = lambda k: mix(mix(_hash(f[0], f[1], f[2] + k), _hash(f[0] + 1, f[1], f[2] + k), u), mix(_hash(f[0], f[1] + 1, f[2] + k), _hash(f[0] + 1, f[1] + 1, f[2] + k), u), v)
    return mix(side(0), side(1), w)


def light(ambient, diffuse, facing, up, net, net_strength, dirt, dirt_amount):
    sun = diffuse * max(0, facing) * (1 + net_strength * max(0, up) * (net - 0.35) * 2)
    return max(0, ambient + sun) * (1 - dirt_amount * dirt)


def curve(v):
    v = np.clip(v, 0, 1)
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)


def uncurve(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def use_unity(name, share):
    """Which demonstrations are trained with Unity's camera pictures. The same choice every time."""
    return int(hashlib.sha256(f"look/{name}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < share
