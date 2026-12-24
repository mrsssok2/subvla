"""Stands in for Unity in offline tests: reads the same job and writes the same files as unity/Assets/Editor/Render.cs.

It follows Unity's own rules (left-handed axes, LookRotation, the sizes of the basic shapes, vertical field of view), not our geometry code, so a
mistake in unity_scene.py shows up as a wrong picture. Light is simple here: no moving light net, no dirt. NOT a check of Unity itself.
"""
import json
import math
from pathlib import Path

import numpy as np

NEAR = 0.03                                     # Render.cs, nearClipPlane


def look_rotation(forward, up):
    """Columns right, up, forward, like Quaternion.LookRotation."""
    f = np.array(forward, float) / np.linalg.norm(forward)
    r = np.cross(up, f)
    r /= np.linalg.norm(r)
    return np.stack([r, np.cross(f, r), f], 1)


def _hit(shape, o, d):
    """Unity's basic shapes in their own axes: cube with side 1, sphere with radius 0.5, cylinder with radius 0.5 from y -1 to 1. Distance, normal."""
    with np.errstate(divide="ignore", invalid="ignore"):
        if shape == "box":
            a, b = (-0.5 - o) / d, (0.5 - o) / d
            lo = np.fmin(a, b)
            t = lo.max(1)
            t = np.where((t <= np.fmax(a, b).min(1)) & (t > 0), t, np.inf)
            k = lo.argmax(1)
            n = np.zeros_like(d)
            n[np.arange(len(d)), k] = -np.sign(d[np.arange(len(d)), k])
            return t, n
        use = [0, 1, 2] if shape == "ball" else [0, 2]
        a, b, c = (d[:, use] ** 2).sum(1), (d[:, use] * o[use]).sum(1), (o[use] ** 2).sum() - 0.25
        q = b * b - a * c
        t = np.where(q >= 0, (-b - np.sqrt(np.maximum(q, 0))) / a, np.inf)
        if shape == "cyl":
            t = np.where((np.abs(o[1] + t * d[:, 1]) <= 1) & (t > 0), t, np.inf)
            cap = (-np.sign(d[:, 1]) - o[1]) / d[:, 1]
            at = o + cap[:, None] * d
            cap = np.where((at[:, 0] ** 2 + at[:, 2] ** 2 <= 0.25) & (cap > 0), cap, np.inf)
        t = np.where(np.isfinite(t) & (t > 0), t, np.inf)
        n = o + np.where(np.isfinite(t), t, 0)[:, None] * d
        if shape == "cyl":
            n[:, 1] = 0
            top = cap < t
            n[top] = np.stack([0 * d[top, 1], -np.sign(d[top, 1]), 0 * d[top, 1]], 1)
            t = np.minimum(t, cap)
        return t, n


def picture(job, eye, view, things):
    """view: 9 numbers of the camera; things: [(thing, 9 numbers)]. Returns [h, w, 3] in 0..1."""
    w, h = eye["width"], eye["height"]
    k = math.tan(math.radians(eye["vfov"]) / 2)
    x, y = np.meshgrid((np.arange(w) + 0.5) / w * 2 - 1, 1 - (np.arange(h) + 0.5) / h * 2)
    M, at = look_rotation(view[3:6], view[6:9]), np.array(view[:3])
    rays = np.stack([x * k * w / h, y * k, np.ones_like(x)], -1).reshape(-1, 3) @ M.T
    long = np.linalg.norm(rays, axis=1, keepdims=True)
    rays /= long
    best, rgb = np.full(len(rays), np.inf), np.zeros((len(rays), 3))
    for thing, p in things:
        T, s, gap = look_rotation(p[3:6], p[6:9]), np.array(thing["scale"]), at - np.array(p[:3])
        near = np.linalg.norm(s * ([0.5, 1, 0.5] if thing["shape"] == "cyl" else 0.5))
        b, c = rays @ gap, gap @ gap - near ** 2
        maybe = np.flatnonzero((c <= 0) | ((b < 0) & (b * b >= c)))
        if not len(maybe):
            continue
        t, n = _hit(thing["shape"], gap @ T / s, rays[maybe] @ T / s)
        closer = t < best[maybe]
        hit = maybe[closer]
        n = n[closer] / s @ T.T
        facing = np.clip(n @ np.array(job["sun"]) / np.maximum(np.linalg.norm(n, axis=1), 1e-9), 0, 1)
        best[hit] = t[closer]
        v = np.clip(np.array(thing["rgb"]) * (job["light"][0] + job["light"][1] * facing)[:, None], 0, 1)
        rgb[hit] = np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)
    best[best < NEAR * long[:, 0]] = np.inf                                 # too close: the shader draws water
    fade = np.exp(-3.912 / job["visibility"] * np.minimum(best, 1000)[:, None] * job["factor"])
    return (rgb * fade + np.array(job["water"]) * (1 - fade)).reshape(h, w, 3)


def draw(job, i):
    f = job["frames"][i]
    things = [(s, s["pose"]) for s in job["still"]] + [(m, f["poses"][9 * k: 9 * k + 9]) for k, m in enumerate(job["moving"])]
    return {e["name"]: picture(job, e, f["eyes"][9 * k: 9 * k + 9], things) for k, e in enumerate(job["cameras"])}


def run(jobs, out):
    """Like Unity's start: 0 all done, 1 some jobs failed."""
    from PIL import Image
    bad = 0
    for file in sorted(Path(jobs).glob("*.json")):
        folder = Path(out) / file.stem
        if (folder / "DONE").exists():
            continue
        try:
            job = json.loads(file.read_text())
            folder.mkdir(parents=True, exist_ok=True)
            for i in range(len(job["frames"])):
                for name, img in draw(job, i).items():
                    Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(folder / f"{name}_{i:04d}.jpg", quality=92)
            (folder / "DONE").write_text(str(len(job["frames"])))
        except (ValueError, KeyError, IndexError):
            bad += 1
    return 1 if bad else 0
