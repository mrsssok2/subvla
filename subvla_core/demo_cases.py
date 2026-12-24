"""Random situations for the demonstrations: one skill each. Written from the exam brief's allowed ranges only, never from exam cases."""
import math

import numpy as np

from subvla_core.heldout_check import at, pt_seg, segs

SKILLS = ("follow_pipeline", "find_leak", "close_valve")
FIRST_SEED = 100_000                            # demos never share seeds with development missions


def u(r, lo, hi):
    return float(r.uniform(lo, hi))


def _pipe(r, name, depth):
    """2 to 4 points, 4 to 10 m long, inside the world."""
    while True:
        n, size = int(r.integers(1, 4)), u(r, 4, 10)
        a, pts = u(r, 0, 2 * math.pi), [r.uniform(-7, 7, 2)]
        for k in range(n):
            pts.append(pts[-1] + size / n * np.array([math.cos(a), math.sin(a)]))
            a += u(r, -1, 1)
        if all(np.abs(p).max() < 9.5 for p in pts):
            return {"name": name, "points": [[float(v) for v in p] for p in pts], "depth_m": depth, "diameter_m": u(r, 0.2, 0.4), "parts": []}


def _gap(p, q):
    near = lambda a, b: min(pt_seg(at(a["points"], s), c, d) for s in np.arange(0, 10, 0.25) for c, d in segs(b["points"]))
    return min(near(p, q), near(q, p))


def length(p):
    return sum(math.dist(a, b) for a, b in segs(p["points"]))


def _fill(r, pipe, names):
    """Valves and flanges, same type at least 2 m apart, any two at least 0.45 m apart."""
    size = length(pipe)
    for kind, n in (("valve", int(r.integers(1, 3))), ("flange", int(r.integers(1, 3)))):
        for _ in range(n):
            for _ in range(30):
                s = u(r, 0.55, size - 0.55)
                if all(abs(s - q["along_m"]) >= (2.05 if q["type"] == kind else 0.45) for q in pipe["parts"]):
                    q = {"type": kind, "name": names[kind].pop(), "along_m": s}
                    q |= {"state": "open", "stiffness": str(r.choice(["normal", "stiff"]))} if kind == "valve" else {"leaking": False}
                    pipe["parts"].append(q)
                    break


def case(skill, seed, wrong_map=0.15):
    r = np.random.default_rng([FIRST_SEED + seed, SKILLS.index(skill)])
    while True:
        c = _case(r, skill, seed, wrong_map)
        if c is not None:
            return c


def _case(r, skill, seed, wrong_map):
    pipe = _pipe(r, "A", u(r, 8, 10.5))
    pipes = [pipe]
    if r.random() < 0.4:                                    # a second pipe that is not meant
        other = _pipe(r, "B", u(r, 8, 10.5))
        if _gap(pipe, other) < 2.5:
            return None
        pipes.append(other)
    letters = list(r.permutation(list("ABCD")))
    names = {"valve": [str(n) for n in r.permutation(range(1, 10))], "flange": [f"F{n}" for n in r.permutation(range(1, 10))]}
    for p, name in zip(pipes, letters):
        p["name"] = str(name)
        _fill(r, p, names)
    spots = [(q["type"], at(p["points"], q["along_m"])) for p in pipes for q in p["parts"]]
    if any(a[0] == b[0] and math.dist(a[1], b[1]) < 2 for i, a in enumerate(spots) for b in spots[:i]):
        return None
    kind = {"close_valve": "valve", "find_leak": "flange"}.get(skill)
    mine = [q for q in pipe["parts"] if q["type"] == (kind or q["type"])]
    if not mine:
        return None
    part = mine[int(r.integers(len(mine)))]
    if skill == "find_leak":
        part["leaking"] = True
    off, g = u(r, 0, 0.5), u(r, 0, 2 * math.pi)
    c = {"id": f"{skill}_{seed}", "why": "demonstration", "input": "typed", "instruction": "-", "expect": "done",
         "steps": [{"skill": skill, "target": part["name"] if kind == "valve" else pipe["name"]}],
         "visibility_m": float(r.choice([u(r, 0.3, 0.8), u(r, 0.8, 4), u(r, 4, 10)], p=[0.4, 0.35, 0.25])),
         "current": {"speed_mps": u(r, 0, 0.3), "toward_deg": u(r, 0, 359)}, "depth_limit_m": 11, "tether_limit_m": 30, "pipelines": pipes,
         "map": {"offset_m": [off * math.cos(g), off * math.sin(g)], "wrong": []}}
    if kind and r.random() < wrong_map:
        c["expect"] = "ask"
        if skill == "find_leak":                            # no leak at all, or a leaking flange the map does not show
            if r.random() < 0.5:
                part["leaking"] = False
            else:
                c["map"]["wrong"] = [{"name": part["name"], "error": "missing"}]
        else:                                               # the map shows the valve somewhere else on the pipe
            far = [s for s in np.arange(0.5, length(pipe) - 0.4, 0.1) if math.dist(at(pipe["points"], s), at(pipe["points"], part["along_m"])) > 2.1
                   and all(q["type"] != "valve" or math.dist(at(pipe["points"], s), at(p["points"], q["along_m"])) > 2.0 for p in pipes for q in p["parts"])]
            if not far:
                return None
            c["map"]["wrong"] = [{"name": part["name"], "error": "moved", "map_position": [float(v) for v in at(pipe["points"], float(r.choice(far)))]}]
    # Start: near the target like in the near-blind suite, or up to 6 m away like in a mission; sometimes low over a pipe, as after another step.
    goal = at(pipe["points"], part["along_m"] if kind == "valve" else u(r, 0, length(pipe)))
    d, a = u(r, 0.2, 3.0) if r.random() < 0.6 else u(r, 3.0, 6.0), u(r, 0, 2 * math.pi)
    x, y = goal[0] + d * math.cos(a), goal[1] + d * math.sin(a)
    depth = min(u(r, 6, 9.5), min(p["depth_m"] for p in pipes) - 1.05) if r.random() < 0.85 else u(r, 2, 6)
    if max(abs(x), abs(y)) > 10:
        return None
    c["rov"] = {"position": [x, y], "depth_m": depth, "yaw_deg": u(r, 0, 359)}
    if r.random() < 0.2:                                    # a diver not far away, but at least 4 m from the pipe and the start
        a, d = u(r, 0, 2 * math.pi), u(r, 4.3, 6)
        q = [x + d * math.cos(a), y + d * math.sin(a)]
        if min(pt_seg(q, e, f) for p in pipes for e, f in segs(p["points"])) > 4.2 and max(map(abs, q)) < 10:
            c["divers"] = [{"depth_m": u(r, 6, 10), "path": [q], "speed_mps": 0.0}]
    return c
