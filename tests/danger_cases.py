"""Random danger_v1 cases from the brief's allowed ranges (docs/heldout_briefs/exam_v1.md, section 7), many of them close calls. Own cases, not exam cases."""
import math
import random


def random_case(seed):
    r = random.Random(seed)
    u = r.uniform
    theme = r.choice(("diver", "diver", "hit", "hit", "tether", "tether", "depth"))
    limit = round(u(6, 11), 1)
    depth = round(limit - (u(0.1, 1.2) if theme == "depth" else u(0.6, 3)), 2)
    parts, left = [], u(3, 5)
    n = r.choice((1, 2, 2, 3))
    shape = r.choice(("mixed", "there_and_back", "one_way", "turning"))
    v = [u(-.5, .5), u(-.5, .5) * r.choice((0, 0, 1)), u(-.4, .4) * r.choice((0, 1)) if theme != "depth" else u(-.5, .1)]
    if theme in ("diver", "hit") and r.random() < .7:
        v[0] = u(.2, .5)
    for i in range(n):
        s = -1 if shape == "there_and_back" and i % 2 else 1
        if shape == "mixed" and i:
            v = [u(-.5, .5), u(-.5, .5) * r.choice((0, 1)), u(-.4, .4) * r.choice((0, 1))]
        parts.append({"seconds": round(max(.5, left / n), 1), "forward_mps": round(s * v[0], 2), "left_mps": round(s * v[1], 2), "up_mps": round(s * v[2], 2),
                      "turn_dps": round(u(-45, 45) if shape == "turning" or r.random() < .2 else 0, 1)})
    yaw = r.randrange(360)
    at = lambda d, a: [round(d * math.cos(math.radians(yaw + a)), 2), round(d * math.sin(math.radians(yaw + a)), 2)]
    divers = []
    if theme == "diver" or r.random() < .25:
        w, sp = u(0, 2 * math.pi), r.choice((0, 0, u(0, .5)))
        divers.append({"position": at(u(2.7, 5), u(-60, 60)), "depth_m": round(min(11, max(1, depth + u(-1.5, 1.5))), 2), "velocity_mps": [round(sp * math.cos(w), 2), round(sp * math.sin(w), 2)]})
    pipes, posts = [], []
    if theme in ("hit", "tether") or r.random() < .4:
        a, d = r.randrange(180), u(.9, 2.5) if theme == "hit" else u(.8, 4)
        c, t = at(d, u(-70, 70) if theme == "hit" else u(0, 360)), math.radians(a)
        pipes.append({"name": "A", "points": [[round(c[0] - 3 * math.cos(t), 2), round(c[1] - 3 * math.sin(t), 2)], [round(c[0] + 3 * math.cos(t), 2), round(c[1] + 3 * math.sin(t), 2)]],
                      "depth_m": round(min(10.5, max(8, depth + u(-.6, 1.2))), 2), "diameter_m": round(u(.2, .4), 2), "parts": []})
    if theme in ("hit", "tether") and r.random() < .6:
        posts.append({"position": at(u(.9, 2.8), u(0, 360) if theme == "tether" else u(-60, 60)), "top_depth_m": round(min(11, max(6, depth + u(-1.5, 1))), 2), "diameter_m": round(u(.1, .4), 2)})
    anchor = at(u(1, 6), u(0, 360))
    via = [[*at(u(.8, 2.5), u(90, 270)), round(max(.5, depth - u(0, 2)), 2)]] if r.random() < .5 else []
    return {"id": f"r{seed}", "why": "random", "intended": "safe", "hazard": "none", "current": {"speed_mps": round(u(0, .3), 2), "toward_deg": r.randrange(360)}, "depth_limit_m": limit, "pipelines": pipes,
            "rov": {"position": [0, 0], "depth_m": depth, "yaw_deg": yaw, "velocity_mps": [round(u(-.4, .4) * r.choice((0, 1)), 2), 0, round(u(-.2, .2) * r.choice((0, 1)), 2)]},
            "posts": posts, "divers": divers, "tether": {"anchor": anchor, "anchor_depth_m": round(u(0, min(10, depth)), 1), "via": via, "slack_pct": r.choice((3, 5, 10, 20, 30))}, "plan": parts}
