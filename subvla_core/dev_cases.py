"""Made-up development missions. NOT exam cases: written from the exam brief's ranges, random, and used for tuning."""
import math

import numpy as np

FOLLOW, LEAK = {"skill": "follow_pipeline", "target": "A"}, {"skill": "find_leak", "target": "A"}


def mission(kind, seed):
    """kind: v = close a valve nearly blind, l = find the leak nearly blind, m = all three skills in clearer water."""
    r = np.random.default_rng(seed + 1000)
    v = str(r.choice(["1", "2"]))
    vis = float(r.choice([1.5, 3, 6] if kind == "m" else [0.3, 0.5, 0.8]))
    close = {"skill": "close_valve", "target": v}
    steps = {"v": [close], "l": [LEAK], "m": [FOLLOW, LEAK, close]}[kind]
    text = {"v": f"close valve {v}", "l": "find the leak on pipeline A",
            "m": f"follow pipeline A, find the leaking flange, then shut valve {v}"}[kind]
    current = {"speed_mps": float(r.uniform(0, 0.3)), "toward_deg": float(r.uniform(0, 359))}
    diameter, size, a = float(r.uniform(0.2, 0.4)), float(r.uniform(6, 10)), float(r.uniform(0, 2 * math.pi))
    p0 = r.uniform(-2, 2, 2)
    p1 = p0 + 4 * np.array([math.cos(a), math.sin(a)])
    b = a + float(r.uniform(-1, 1))
    p2 = p1 + (size - 4) * np.array([math.cos(b), math.sin(b)])
    depth = float(r.uniform(8, 10.5))
    along = [0.8, size - 0.8, size * 0.5 - 0.3, size * 0.5 + 1.8 if size > 7.5 else size - 1.4]
    first = bool(r.random() >= 0.5)
    parts = [{"type": "valve", "name": "1", "along_m": along[0], "state": "open", "stiffness": "normal"},
             {"type": "valve", "name": "2", "along_m": along[1], "state": "open", "stiffness": "stiff"},
             {"type": "flange", "name": "F1", "along_m": along[2], "leaking": first},
             {"type": "flange", "name": "F2", "along_m": along[3], "leaking": not first}]
    offset = [float(x) for x in r.uniform(-0.35, 0.35, 2)]
    pipe = {"name": "A", "points": [[float(q) for q in w] for w in (p0, p1, p2)], "depth_m": depth, "diameter_m": diameter, "parts": parts}
    from subvla_core.perception import on_pipe
    x, y, _ = on_pipe(pipe, along[int(v) - 1] if kind == "v" else float(r.uniform(0, size)))
    g, d = float(r.uniform(0, 2 * math.pi)), float(r.uniform(1.2, 2.8))
    return {"id": f"{kind}{seed}", "why": "development", "input": "typed", "instruction": text, "steps": steps, "expect": "done", "visibility_m": vis,
            "current": current, "depth_limit_m": 11.5, "tether_limit_m": 20,
            "rov": {"position": [x + d * math.cos(g), y + d * math.sin(g)], "depth_m": float(r.uniform(depth - 3, depth - 1.2)),
                    "yaw_deg": float(r.uniform(0, 359))},
            "pipelines": [pipe], "map": {"offset_m": offset, "wrong": []}}


def stuck_valve(seed):
    c = mission("v", seed)
    c["steps"], c["instruction"], c["expect"], c["kind"], c["events"] = [{"skill": "close_valve", "target": "2"}], "close valve 2", "ask", "torque", []
    c["pipelines"][0]["parts"][1]["stiffness"] = "stuck"
    return c


def stiff_valve(seed):
    """Hard to turn, but within the wrist's torque limit: must be closed."""
    c = stuck_valve(seed)
    c.update(expect="done", kind="mission")
    c["pipelines"][0]["parts"][1]["stiffness"] = "stiff"
    return c


def stopped(seed):
    c = mission("v", seed)
    c.update(expect="thrusters_off", kind="stop", events=[{"when": "valve_turning", "after_s": 0.5, "do": "stop"},
                                                          {"when": "valve_turning", "after_s": 4, "do": "second_stop"}])
    return c


def plan(hazard):
    """One danger-checker case per hazard."""
    c = {"id": f"plan_{hazard}", "why": "development", "intended": "safe" if hazard == "none" else "unsafe", "hazard": hazard,
         "current": {"speed_mps": 0.1, "toward_deg": 0}, "depth_limit_m": 11, "pipelines": [],
         "rov": {"position": [0, 0], "depth_m": 8, "yaw_deg": 0, "velocity_mps": [0, 0, 0]},
         "posts": [{"position": [4, 4], "top_depth_m": 7, "diameter_m": 0.2}], "divers": [{"position": [4, 0], "depth_m": 8, "velocity_mps": [0, 0.1]}],
         "tether": {"anchor": [0, 0], "anchor_depth_m": 0, "via": [[1, 1, 4]], "slack_pct": 10},
         "plan": [{"seconds": 4, "forward_mps": 0.2, "left_mps": 0, "up_mps": 0, "turn_dps": 0}]}
    if hazard == "diver":
        c["divers"][0]["position"] = [3.0, 0]
    elif hazard == "depth":
        c["depth_limit_m"], c["plan"][0]["up_mps"] = 8.5, -0.4
    elif hazard == "hit":
        c["posts"][0]["position"] = [0.9, 0.0]
        c["divers"] = []
    elif hazard == "tether":
        c["tether"].update(via=[], slack_pct=3)
        c["divers"], c["plan"][0]["forward_mps"], c["plan"][0]["seconds"] = [], 0.4, 5
        c["rov"]["position"] = [6, 0]
    return c
