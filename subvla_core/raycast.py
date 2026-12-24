"""A small ray-caster over layout.solids: distance, colour and echo strength per ray. Stands in for Gazebo's sensors in offline tests."""
import math

import numpy as np

from subvla_core.layout import COLOR, ECHO


def cast(origin, dirs, solids):
    """origin [3], dirs [n, 3] unit vectors. Returns distance [n] (inf = nothing), index of the solid [n] (-1)."""
    best, who = np.full(len(dirs), np.inf), np.full(len(dirs), -1)
    for i, s in enumerate(solids):
        o = np.asarray(origin, float) - s.pos
        size = max(s.size) if s.kind != "seabed" else 1e9
        # quick skip: rays that pass the bounding ball
        b = dirs @ o
        c = o @ o - (size * 0.9 + 0.05) ** 2 if s.shape == "box" else o @ o - (math.hypot(s.size[0], s.size[-1] / 2) + 0.01) ** 2
        maybe = np.nonzero((c <= 0) | ((b < 0) & (b * b >= c)))[0]
        if not len(maybe):
            continue
        cy, sy = math.cos(s.yaw), math.sin(s.yaw)
        turn = np.array([[cy, sy, 0], [-sy, cy, 0], [0, 0, 1.0]])
        p, d = turn @ o, dirs[maybe] @ turn.T
        with np.errstate(divide="ignore", invalid="ignore"):
            if s.shape == "box":
                h = np.array(s.size) / 2
                a, z = (-h - p) / d, (h - p) / d
                near, far = np.fmin(a, z).max(1), np.fmax(a, z).min(1)
                t = np.where((near <= far) & (near > 1e-6), near, np.inf)
            elif s.shape == "ball":
                bb = d @ p
                q = bb * bb - (p @ p - s.size[0] ** 2)
                t = np.where(q >= 0, -bb - np.sqrt(np.maximum(q, 0)), np.inf)
            else:
                k = [0, 1, 2] if s.upright else [1, 2, 0]           # last = axis
                e, f = p[k], d[:, k]
                r, half = s.size[0], s.size[1] / 2
                aa = f[:, 0] ** 2 + f[:, 1] ** 2
                bb = f[:, 0] * e[0] + f[:, 1] * e[1]
                q = bb * bb - aa * (e[0] ** 2 + e[1] ** 2 - r * r)
                side = np.where(q >= 0, (-bb - np.sqrt(np.maximum(q, 0))) / aa, np.inf)
                side = np.where(np.abs(e[2] + side * f[:, 2]) <= half, side, np.inf)
                cap = (-np.sign(f[:, 2]) * half - e[2]) / f[:, 2]
                cap = np.where((e[0] + cap * f[:, 0]) ** 2 + (e[1] + cap * f[:, 1]) ** 2 <= r * r, cap, np.inf)
                side, cap = np.where(side > 1e-6, side, np.inf), np.where(cap > 1e-6, cap, np.inf)
                t = np.fmin(side, cap)
        t = np.where(np.isfinite(t) & (t > 1e-6), t, np.inf)
        closer = t < best[maybe]
        best[maybe[closer]], who[maybe[closer]] = t[closer], i
    return best, who


def colors(who, solids):
    table = np.array([COLOR[s.kind] for s in solids] + [(0.0, 0.0, 0.0)])
    return table[who]


def echoes(who, solids):
    return np.array([ECHO[s.kind] for s in solids] + [0.0])[who]
