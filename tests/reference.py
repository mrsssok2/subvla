"""Slow, simple reference for the danger checker. Written separately on purpose: pure Python, tiny time steps, one vehicle with
its own lag and leak, exact segment distances to many body points. It is still a toy: NOT Gazebo and NOT TetherDyn.
"""
import math

DT = 0.01


def seg_dist(p, a, b):
    d = [b[i] - a[i] for i in range(3)]
    n = sum(x * x for x in d)
    t = 0 if n == 0 else max(0, min(1, sum((p[i] - a[i]) * d[i] for i in range(3)) / n))
    return math.dist(p, [a[i] + t * d[i] for i in range(3)])


def body_points():
    pts = [(x, y, z) for x in (-.3, -.15, 0, .15, .3) for y in (-.3, -.15, 0, .15, .3) for z in (-.2, 0, .2)]
    return pts + [(x, y, z) for x in (.45, .6) for y in (-.1, 0, .1) for z in (-.2, -.05, .1)]


BODY = body_points()


def outcome(scene, plan, lag=0.5, leak=0.1):
    """Smallest free distances over the plan: diver (to a diver), hit (to anything solid), depth (to the limit)."""
    x, y, z = scene.pos[0], scene.pos[1], -scene.pos[2]
    yaw = math.radians(scene.yaw_deg)
    c, s = math.cos(yaw), math.sin(yaw)
    f, l, u = scene.vel
    vx, vy, vz, w = c * f - s * l, s * f + c * l, u, 0.0
    solid = []
    for pts, depth, r in scene.pipes:
        solid += [((*a, -depth), (*b, -depth), r) for a, b in zip(pts, pts[1:])]
    solid += [((px, py, -d), (px, py, -d), r) for px, py, d, r in scene.parts]
    solid += [((px, py, -12.0), (px, py, -top), r) for px, py, top, r in scene.posts]
    low = {"diver": 99.0, "hit": 99.0, "depth": 99.0}
    t, k = 0.0, 0
    for sec, f, l, u, turn in plan:
        for _ in range(round(sec / DT)):
            if k % 5 == 0:
                c, s = math.cos(yaw), math.sin(yaw)
                pts = [(x + c * a - s * b, y + s * a + c * b, z + h) for a, b, h in BODY]
                for (dx, dy, dd), (ux, uy) in scene.divers:
                    low["diver"] = min(low["diver"], min(math.dist(p, (dx + ux * t, dy + uy * t, -dd)) for p in pts))
                near = [q for q in solid if seg_dist((x, y, z), q[0], q[1]) < 1.5]
                for a, b, r in near:
                    low["hit"] = min(low["hit"], min(seg_dist(p, a, b) for p in pts) - r)
                low["hit"] = min(low["hit"], z - 0.2 + 12.0)
                low["depth"] = min(low["depth"], scene.depth_limit + z)
            c, s = math.cos(yaw), math.sin(yaw)
            tx, ty = c * f - s * l + leak * scene.current[0], s * f + c * l + leak * scene.current[1]
            vx += (tx - vx) * DT / lag
            vy += (ty - vy) * DT / lag
            vz += (u - vz) * DT / lag
            w += (math.radians(turn) - w) * DT / lag
            x, y, z, yaw = x + vx * DT, y + vy * DT, z + vz * DT, yaw + w * DT
            t += DT
            k += 1
    return low
