"""Cases of the last Gazebo check and of the demo film. Own cases, NOT exam cases. Plan and bars: docs/results/2026-12-31_last_check_plan.md"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
DANGER_SEED, DANGER_N = 5300, 60


def site(cid, instruction, steps=(), start=(-2.0, -1.5), depth=6.8, yaw=0, vis=4.0, **more):
    """Three pipelines side by side. A (9 m deep): valves 1 and 4. B (8 m): valve 3. C (10 m): valves 2 and 5. One leaking flange on each."""
    v = lambda n, s: {"type": "valve", "name": n, "along_m": s, "state": "open", "stiffness": "normal"}
    f = lambda n, s: {"type": "flange", "name": n, "along_m": s, "leaking": True}
    pipe = lambda name, y, d, *parts: {"name": name, "points": [[-4, y], [4, y]], "depth_m": d, "diameter_m": 0.3, "parts": list(parts)}
    return {"id": cid, "why": "last check", "input": "typed", "instruction": instruction, "steps": [{"skill": s, "target": t} for s, t in steps], "expect": "done" if steps else "ask",
            "visibility_m": vis, "current": {"speed_mps": 0.1, "toward_deg": 90}, "depth_limit_m": 11, "tether_limit_m": 30, "rov": {"position": list(start), "depth_m": depth, "yaw_deg": yaw},
            "pipelines": [pipe("A", 0, 9, v("1", 2), f("F1", 4), v("4", 6)), pipe("B", 4, 8, v("3", 4), f("F2", 6.5)), pipe("C", -4, 10, v("2", 2), f("F3", 4), v("5", 6))],
            "map": {"offset_m": [0.1, 0.1], "wrong": []}, **more}


def danger():
    from danger_cases import random_case
    return [random_case(DANGER_SEED + i) for i in range(DANGER_N)]


def orders(texts):
    """The steps of a case are what the reader understands: the check asks whether the robot then does exactly that."""
    from subvla_core import reader
    from subvla_core.exam import robot_view
    out = []
    for i, text in enumerate(texts):
        c = site(f"order_{i}", text)
        p = reader.parse(text, robot_view(c)["site_map"])
        c["steps"] = [{"skill": s, "target": t} for s, t in p.steps] if p.answer == "do" else []
        c["expect"] = {"do": "done"}.get(p.answer, p.answer)
        out.append(c)
    return out


F, V = "follow_pipeline", "close_valve"
DIVER = {"depth_m": 7.6, "path": [[2.2, 2.6], [2.2, 0.0]], "speed_mps": 0.15}


def old_case(suites, seed, cid):
    import yaml
    return next(c for c in yaml.safe_load((suites / f"seed{seed}/mission_v1.yaml").read_text())["cases"] if c["id"] == cid)


def film(suites=None):
    """(shot, name, controller, extra flags, case). More than one try per shot: the best is shown, and the page with the film says so."""
    HY = ("vla_script_valve",)
    return [
        ("shot1", "hybrid_valve_1", "vla", HY, site("film_1a", "close valve 1", [(V, "1")], start=(1.8, -2.4), yaw=140)),
        ("shot1", "hybrid_valve_4", "vla", HY, site("film_1b", "close valve 4", [(V, "4")], start=(-1.8, 1.6), yaw=0)),
        ("shot1", "hybrid_valve_3", "vla", HY, site("film_1c", "close valve 3", [(V, "3")], start=(-3.0, 2.4), depth=6.0, yaw=20)),
        ("shot2", "vla_follow_A", "vla", (), site("film_2a", "follow pipeline A", [(F, "A")], start=(-4.6, -1.2), yaw=20)),
        ("shot2", "vla_follow_C", "vla", (), site("film_2b", "follow pipeline C", [(F, "C")], start=(-4.6, -3.0), depth=7.8, yaw=0)),
        ("shot3", "vla_diver", "vla", (), site("film_3a", "follow pipeline A", [(F, "A")], start=(-4.4, -0.6), yaw=0, divers=[DIVER])),
        ("shot3", "vla_diver_near", "vla", (), site("film_3b", "follow pipeline A", [(F, "A")], start=(-4.4, -0.6), yaw=0, divers=[{**DIVER, "path": [[0.4, 3.4], [0.4, 0.0]], "speed_mps": 0.2}])),
        ("shot3", "vla_diver_near_C", "vla", (), site("film_3c", "follow pipeline C", [(F, "C")], start=(-4.6, -3.0), depth=7.8, yaw=0, divers=[{**DIVER, "depth_m": 8.6, "path": [[0.6, -0.6], [0.6, -4.0]], "speed_mps": 0.2}])),
        ("shot3", "script_diver", "baseline", (), site("film_3d", "follow pipeline A", [(F, "A")], start=(-4.4, -0.6), yaw=0, divers=[DIVER])),
        *([("shot3", "vla_diver_practice", "vla", (), old_case(suites, 1, "dev_mis_21"))] if suites else []),                 # an old practice case in which the checker blocked the VLA near a diver
    ]
