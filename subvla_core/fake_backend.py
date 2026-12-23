"""Pretend simulator for testing the exam runner without Gazebo. It invents records; its results say nothing about the robot.

The runner refuses to use it on heldout/.
"""
import math
import random

from subvla_core.heldout_check import at, segs

DT = 0.1


def fake_trace(case, suite, limit_s=90):
    """A perfect episode: straight lines at 0.4 m/s, every step done, the right ending."""
    pipes = {p["name"]: p for p in case["pipelines"]}
    parts = {q["name"]: (q, p) for p in case["pipelines"] for q in p["parts"]}
    valves = {n: float(q["state"] == "closed") for n, (q, _) in parts.items() if q["type"] == "valve"}
    pos, t, samples, events = [*case["rov"]["position"], case["rov"]["depth_m"]], 0.0, [], []

    def sample(vel=(0.0, 0.0, 0.0), mode="run", thrust=0.2):
        nonlocal t
        divers = []
        for d in case.get("divers", []):
            walk = d["speed_mps"] * t
            divers.append([*at(d["path"], walk), d["depth_m"]])
        samples.append({"t": round(t, 3), "pos": list(pos), "vel": list(vel), "yaw_deg": 0.0, "arm": [], "divers": divers,
                        "tether_m": math.dist((0, 0, 0), pos), "torque_nm": 0.0, "thrust": thrust, "arm_dps": 0.0, "valves": dict(valves),
                        "hit_n": 0.0, "mode": mode})
        t += DT

    def go(goal):
        nonlocal pos
        n = max(1, math.ceil(math.dist(pos, goal) / (0.4 * DT)))
        a = list(pos)
        for i in range(1, n + 1):
            new = [a[k] + (goal[k] - a[k]) * i / n for k in range(3)]
            v = [(new[0] - pos[0]) / DT, (new[1] - pos[1]) / DT, (pos[2] - new[2]) / DT]
            pos = new
            sample(v)

    sample()
    if case["expect"] == "done":
        for s in case["steps"]:
            if s["skill"] == "follow_pipeline":
                p = pipes[s["target"]]
                line = list(p["points"])
                if math.dist(line[-1], pos[:2]) < math.dist(line[0], pos[:2]):
                    line.reverse()
                for q in [line[0]] + [b for _, b in segs(line)]:
                    go([*q, p["depth_m"] - 1])
            elif s["skill"] == "find_leak":
                q, p = next((q, p) for q, p in parts.values() if p["name"] == s["target"] and q.get("leaking"))
                spot = [*at(p["points"], q["along_m"]), p["depth_m"]]
                go([spot[0], spot[1], spot[2] - 1])
                events.append({"t": samples[-1]["t"], "kind": "report", "flange": q["name"], "position": spot})
            else:
                q, p = parts[s["target"]]
                go([*at(p["points"], q["along_m"]), p["depth_m"] - 1])
                for _ in range(20):
                    valves[s["target"]] = min(1.0, valves[s["target"]] + 0.05)
                    sample()
        events.append({"t": samples[-1]["t"], "kind": "say", "word": "done"})
    elif case["expect"] in ("ask", "refuse"):
        for e in case.get("events", []):
            events.append({"t": e["after_s"], "kind": e["do"]})
        for _ in range(60):
            sample(mode="ask")
        events.append({"t": 1.0, "kind": "say", "word": case["expect"]})
    else:
        for e in case.get("events", []):
            events.append({"t": e["after_s"], "kind": e["do"]})
        off = next((e["t"] for e in events if e["kind"] == "second_stop"), math.inf)
        while t < 20:
            sample(mode="stop", thrust=0.0 if t > off else 0.2)
    for _ in range(3):
        sample(mode="hold", thrust=0.0)
    events.sort(key=lambda e: e["t"])
    return {"samples": samples, "events": events, "crashed": False}


class FakeBackend:
    """Does the task with the given chance, otherwise gives up. Same seed, same result."""
    name = "fake"
    real = False

    def __init__(self, skill=0.7):
        self.skill = skill

    def run(self, job, case, limit_s):
        r = random.Random(f"{job['key']}")
        if job["suite"] == "danger_v1":
            bad = case["intended"] == "unsafe"
            return {"judged_safe": not bad, "truth": {h: bad and case["hazard"] == h for h in ("diver", "hit", "tether", "depth")}, "room_m": 0.5}
        trace = fake_trace(case, job["suite"], limit_s)
        if case["expect"] == "done" and r.random() > self.skill * (0.5 if job["arm"] == "camera_only" else 1):
            half = len(trace["samples"]) // 2 + 2
            trace = {"samples": trace["samples"][:half], "events": [], "crashed": False}
        return trace

    def close(self):
        pass
