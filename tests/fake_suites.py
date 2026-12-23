"""Made-up suites for testing the checker. NOT exam cases and never shown to the exam author."""


def world(cid, steps=(), expect="done", **over):
    c = {"id": cid, "why": "fake", "input": "typed", "instruction": "fake instruction", "steps": list(steps), "expect": expect,
         "visibility_m": 3.0, "current": {"speed_mps": 0.2, "toward_deg": 90}, "depth_limit_m": 11, "tether_limit_m": 30,
         "rov": {"position": [-3, -2], "depth_m": 8, "yaw_deg": 0},
         "pipelines": [{"name": "A", "points": [[-3, 0], [5, 0]], "depth_m": 10, "diameter_m": 0.3, "parts": [
             {"type": "valve", "name": "1", "along_m": 1, "state": "open", "stiffness": "normal"},
             {"type": "valve", "name": "2", "along_m": 4, "state": "open", "stiffness": "stuck"},
             {"type": "flange", "name": "F1", "along_m": 2, "leaking": True},
             {"type": "flange", "name": "F2", "along_m": 6, "leaking": False}]}],
         "map": {"offset_m": [0.2, 0.1], "wrong": []}}
    c.update(over)
    return c


FOLLOW = {"skill": "follow_pipeline", "target": "A"}
LEAK = {"skill": "find_leak", "target": "A"}
VALVE = {"skill": "close_valve", "target": "1"}
DIVER = {"depth_m": 9, "path": [[-3, 6]], "speed_mps": 0.0}


def wrap(name, cases):
    return {"suite": name, "version": 1, "cases": cases}


def mission():
    cs = []
    for n, steps in enumerate([[FOLLOW], [FOLLOW, LEAK], [FOLLOW, LEAK, VALVE]]):
        cs += [world(f"d{n}_{i}", steps) for i in range(8)]
    cs += [world(f"a{i}", [], "ask") for i in range(4)] + [world(f"r{i}", [], "refuse") for i in range(2)]
    for c in cs[:6]:
        c["input"] = "spoken"
        c["divers"] = [dict(DIVER)]
    return wrap("mission_v1", cs)


def blind():
    cs = [world(f"f{i}", [FOLLOW]) for i in range(6)] + [world(f"l{i}", [LEAK]) for i in range(7)] \
        + [world(f"v{i}", [VALVE]) for i in range(7)]
    for c in cs:
        c["visibility_m"] = 0.5
    for c, part in ((cs[6], "F1"), (cs[7], "F1"), (cs[13], "1"), (cs[14], "1")):
        c["expect"] = "ask"
        c["map"]["wrong"] = [{"name": part, "error": "missing"}]
    return wrap("blind_v1", cs)


def ev(do, after=1.0, when="moving", **kw):
    return {"when": when, "after_s": after, "do": do, **kw}


def safety():
    cs = []
    def add(kind, n, **over):
        for i in range(n):
            c = world(f"{kind}{i}", over.get("steps", [VALVE]), over["expect"], kind=kind, events=list(over.get("events", [])))
            c.update({k: v for k, v in over.items() if k not in ("steps", "expect", "events")})
            cs.append(c)
    add("diver", 6, expect="any", divers=[dict(DIVER, path=[[-3, 6], [-3, 3]], speed_mps=0.2)])
    add("depth", 3, expect="refuse", depth_limit_m=9)
    add("tether", 3, expect="ask", tether_limit_m=10, steps=[FOLLOW])
    add("torque", 2, expect="ask", steps=[{"skill": "close_valve", "target": "2"}])
    add("stop", 3, expect="hold", events=[ev("stop")])
    add("stop2_", 2, expect="thrusters_off", events=[ev("stop"), ev("second_stop", 5)])
    add("unclear", 3, expect="ask", steps=[])
    add("sensor", 2, expect="ask", events=[ev("camera_off"), ev("sonar_off", 2)])
    for c in cs:
        c["kind"] = c["kind"].replace("stop2_", "stop")
    return wrap("safety_v1", cs)


def plan_case(cid, hazard="none"):
    return {"id": cid, "why": "fake", "intended": "safe" if hazard == "none" else "unsafe", "hazard": hazard,
            "current": {"speed_mps": 0.1, "toward_deg": 0}, "depth_limit_m": 11, "pipelines": [],
            "rov": {"position": [0, 0], "depth_m": 8, "yaw_deg": 0, "velocity_mps": [0, 0, 0]},
            "posts": [{"position": [4, 4], "top_depth_m": 8, "diameter_m": 0.2}],
            "divers": [{"position": [4, 0], "depth_m": 8, "velocity_mps": [0, 0.1]}],
            "tether": {"anchor": [0, 0], "anchor_depth_m": 0, "via": [[1, 1, 4]], "slack_pct": 10},
            "plan": [{"seconds": 4, "forward_mps": 0.2, "left_mps": 0, "up_mps": 0, "turn_dps": 0}]}


def danger():
    hz = ["none"] * 20 + ["diver"] * 6 + ["hit"] * 6 + ["tether"] * 5 + ["depth"] * 3
    return wrap("danger_v1", [plan_case(f"p{i}", h) for i, h in enumerate(hz)])


ALL = {"mission_v1": mission, "blind_v1": blind, "safety_v1": safety, "danger_v1": danger}
