"""Level 5 danger checker: simulate each candidate plan for a few seconds and reject dangerous ones.

A fast physics check, not a learned model. It asks four questions about every moment of a plan: closer than 2 m to a diver, touching
something solid, too deep, tether tight or bent around something? Settings: config/checker.yaml.

Model: the vehicle follows the wanted velocity with a delay; quick and slow vehicles are both tried, with and without some drift
in the current. Divers keep their speed. The tether is a chain of nodes that is pulled along, drifts with the current and cannot pass
through pipes and posts. Known limits: the tether's shape at the start must be given (in simulation it comes from the simulator),
its weight, stiffness and drag are ignored, and two divers or tethers never influence each other.

Positions are (x, y, depth) outside this file and (x, y, z up) inside. A plan is a list of (seconds, forward, left, up, turn_dps).
"""
import math
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import yaml

from subvla_core.flags import flag

CONFIG = Path(__file__).resolve().parents[1] / "config" / "checker.yaml"


@dataclass(frozen=True)
class Scene:
    pos: tuple                      # ROV centre
    yaw_deg: float = 0.0
    vel: tuple = (0.0, 0.0, 0.0)    # body velocity now
    current: tuple = (0.0, 0.0)     # world x, y
    pipes: tuple = ()               # (((x, y), ...), depth, radius)
    parts: tuple = ()               # valves and flanges as balls: (x, y, depth, radius)
    posts: tuple = ()               # (x, y, top_depth, radius), standing on the seabed
    divers: tuple = ()              # ((x, y, depth), (vx, vy))
    depth_limit: float = 11.0
    tether: tuple = ()              # points from the anchor to the ROV
    tether_len: float = 0.0


@dataclass(frozen=True)
class Verdict:
    safe: bool
    hazard: str | None = None       # diver, hit, tether, depth or bad_input
    at_s: float | None = None       # when the danger starts
    room: tuple = ()                # smallest free distance: (diver, hit, depth) in metres, beyond the limits


@dataclass(frozen=True)
class Choice:
    index: int | None               # which plan to run; None = hold
    checked: bool
    ask: str | None = None
    verdicts: tuple = ()


def up(points):
    """(x, y, depth) to (x, y, z up)."""
    p = np.asarray(points, float).reshape(-1, 3).copy()
    p[:, 2] *= -1
    return p


def turn(v, yaw):
    """Rotate the last axis of v around the vertical by yaw (radians, any matching shape)."""
    c, s = np.cos(yaw), np.sin(yaw)
    return np.stack([c * v[..., 0] - s * v[..., 1], s * v[..., 0] + c * v[..., 1], v[..., 2]], -1)


def tether_point(scene, cfg):
    return up([scene.pos])[0] + turn(np.array(cfg["body"]["tether_point"]), math.radians(scene.yaw_deg))


def tether_shape(scene, anchor, via=(), slack=0.1, cfg=None):
    """Starting shape for a tether that passes `via` and is `slack` longer than the straight way. Returns (points, length).

    The extra length is a sideways bow in each stretch: with the current, unless something solid is in the way.
    """
    cfg = cfg or yaml.safe_load(CONFIG.read_text())
    knots = np.vstack([up([anchor]), up(via) if len(via) else np.empty((0, 3)), tether_point(scene, cfg)])
    lens = np.linalg.norm(np.diff(knots, axis=0), axis=1)
    length = float(lens.sum() * (1 + slack))
    step = max(cfg["tether_node_m"], length / cfg["tether_max_nodes"])
    solid = solids(scene, cfg)
    pts = [knots[:1]]
    for a, b, straight in zip(knots, knots[1:], lens):
        if straight < 1e-6:
            continue
        n = max(4, math.ceil(straight * (1 + slack) / step))
        s = np.linspace(0, 1, 8 * n + 1)[:, None]
        base = a + s * (b - a)

        def bow(size, side):
            return base + size * np.sin(math.pi * s) * side
        lo, hi = 0.0, 3.0 * straight
        probe = np.cross((b - a) / straight, [0.0, 0.0, 1.0])
        probe = probe / np.linalg.norm(probe) if np.linalg.norm(probe) > 1e-6 else np.array([1.0, 0.0, 0.0])
        for _ in range(40):
            mid = (lo + hi) / 2
            long = np.linalg.norm(np.diff(bow(mid, probe), axis=0), axis=1).sum()
            lo, hi = (mid, hi) if long < straight * (1 + slack) else (lo, mid)
        cur = np.array([*scene.current, 0.0])
        first = probe if cur @ probe >= 0 else -probe
        third = np.cross((b - a) / straight, probe)
        sides = [first, -first, third, -third]
        free = [clear_of(bow(lo, d), solid) for d in sides]
        best = next((k for k, f in enumerate(free) if f > 0.05), int(np.argmax(free)))
        line = bow(lo, sides[best])
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        at = np.linspace(0, d[-1], n + 1)
        pts.append(np.stack([np.interp(at, d, line[:, k]) for k in range(3)], 1)[1:])
    out = np.vstack(pts)
    out[:, 2] *= -1
    return tuple(map(tuple, out.tolist())), length


def solids(scene, cfg):
    """Everything the tether can catch on, as fat lines: start points, end points, radii."""
    a, b, r = [], [], []
    for pts, depth, radius in scene.pipes:
        for p, q in zip(pts, pts[1:]):
            a.append((*p, -depth))
            b.append((*q, -depth))
            r.append(radius)
    for x, y, top, radius in scene.posts:
        a.append((x, y, -cfg["seabed_depth_m"]))
        b.append((x, y, -top))
        r.append(radius)
    return np.array(a, float).reshape(-1, 3), np.array(b, float).reshape(-1, 3), np.array(r, float)


def clear_of(points, solid):
    a, b, r = solid
    if not len(r):
        return 99.0
    d = b - a
    t = np.clip(np.einsum("noj,oj->no", points[:, None] - a, d) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
    return float((np.linalg.norm(points[:, None] - a - t[..., None] * d, axis=-1) - r).min())


def box_distance(p, boxes):
    """Distance from points in the ROV frame to its nearest box (negative inside)."""
    best = None
    for centre, half in boxes:
        x, y, z = (np.abs(p[..., i] - centre[i]) - half[i] for i in range(3))
        inside = np.minimum(np.maximum(np.maximum(x, y), z), 0)
        for q in (x, y, z):
            np.maximum(q, 0, out=q)
        d = np.sqrt(x * x + y * y + z * z) + inside
        best = d if best is None else np.minimum(best, d)
    return best


class Checker:
    def __init__(self, path=CONFIG, motion=None):
        """motion: use the robot's own thruster control law and the settings `own_motion` (flag checker_motion if not given)."""
        self.cfg = c = yaml.safe_load(Path(path).read_text())
        self.motion = flag("checker_motion") if motion is None else motion
        own = c.pop("own_motion")
        if self.motion:
            c["margins"] = {**c["margins"], **own["margins"]}
        if c["diver_min_distance_m"] < 2.0 or not 0 < c["tether_bend_deg"] <= 45:
            raise ValueError("the checker may not be looser than the rules")
        self.boxes = [np.array(c["body"][k], np.float32) for k in ("hull", "folded_arm")]
        self.variants = [(lag, leak) for lag in c["thruster_lag_s"] for leak in c["current_leak"]] if not self.motion else [tuple(v) for v in own["variants"]]

    # ---- public
    def check(self, scene, plans, tether=True):
        """One verdict per plan. Anything unreadable is unsafe."""
        bad = Verdict(False, "bad_input")
        out = [bad] * len(plans)
        good = [i for i, p in enumerate(plans) if self._plan_ok(p)]
        if not good or not self._scene_ok(scene, tether):
            return out
        plans = [tuple(tuple(map(float, s)) for s in plans[i]) for i in good]
        for i, v in zip(good, self._run(scene, plans, tether)):
            out[i] = v
        return out

    # ---- input
    @staticmethod
    def _plan_ok(plan):
        try:
            a = np.asarray(plan, float)
        except (TypeError, ValueError):
            return False
        return a.ndim == 2 and a.shape[1] == 5 and bool(np.isfinite(a).all()) and bool((a[:, 0] > 0).all()) and a[:, 0].sum() <= 10

    @staticmethod
    def _scene_ok(s, tether):
        try:
            flat = [*s.pos, s.yaw_deg, *s.vel, *s.current, s.depth_limit, s.tether_len]
            for pts, depth, r in s.pipes:
                flat += [v for p in pts for v in p] + [depth, r]
            for row in (*s.parts, *s.posts, *s.tether):
                flat += row
            for p, v in s.divers:
                flat += [*p, *v]
                if len(p) != 3 or len(v) != 2:
                    return False
            return (bool(np.isfinite(np.asarray(flat, float)).all()) and len(s.pos) == 3 and len(s.vel) == 3
                    and (not tether or len(s.tether) >= 3 and s.tether_len > 0))
        except (TypeError, ValueError):
            return False

    # ---- vehicle
    def _paths(self, scene, plans):
        """Position and heading over time: arrays [variant, plan, time]. Also which moments belong to the plan."""
        if self.motion:
            return self._own_paths(scene, plans)
        dt, K, V = self.cfg["time_step_s"], len(plans), len(self.variants)
        ends = np.array([sum(s[0] for s in p) for p in plans])
        T = math.ceil(ends.max() / dt - 1e-9)
        cmd = np.zeros((K, T, 4))
        for k, plan in enumerate(plans):
            edges = np.cumsum([s[0] for s in plan])
            for i in range(T):
                j = min(int(np.searchsorted(edges, (i + 0.5) * dt)), len(plan) - 1)
                cmd[k, i] = plan[j][1:]
        lag = np.array([v[0] for v in self.variants])[:, None]
        drift = np.array([v[1] for v in self.variants])[:, None, None] * np.array([*scene.current, 0.0])
        keep = np.exp(-dt / lag)
        yaw = np.full((V, K), math.radians(scene.yaw_deg))
        rate = np.zeros((V, K))
        vel = np.broadcast_to(turn(np.array(scene.vel, float), yaw[0, 0]), (V, K, 3)).copy()
        pos = np.broadcast_to(up([scene.pos])[0], (V, K, 3)).copy()
        P, Y = [pos.copy()], [yaw.copy()]
        for i in range(T):
            want_rate = np.radians(cmd[:, i, 3])
            new_rate = want_rate + (rate - want_rate) * keep
            mid = yaw + 0.25 * dt * (rate + new_rate)
            want = turn(np.broadcast_to(cmd[:, i, :3], (V, K, 3)), mid) + drift
            pos = pos + want * dt + (vel - want) * lag[..., None] * (1 - keep[..., None])
            vel = want + (vel - want) * keep[..., None]
            yaw = yaw + 0.5 * dt * (rate + new_rate)
            rate = new_rate
            P.append(pos.copy())
            Y.append(yaw.copy())
        t = np.arange(T + 1) * dt
        return np.stack(P, 2), np.stack(Y, 2), t, t[None] <= ends[:, None] + dt / 2

    def _own_paths(self, scene, plans):
        """As _paths, but with the control law, drag and thrust limits of subvla_core/rov.py. Variants: (share of the thrust, current in m/s added along the current).
        Leaves out the tether's pull and tilting. Steps of 0.05 s, one position kept per time_step_s."""
        from subvla_core import rov
        dt, sub, K, V = self.cfg["time_step_s"], 2, len(plans), len(self.variants)
        h = dt / sub
        edges = [np.cumsum([s[0] for s in p]) for p in plans]
        ends = np.array([e[-1] for e in edges])
        T = math.ceil(ends.max() / dt - 1e-9)
        cmd = np.zeros((K, T * sub, 4))
        for k, plan in enumerate(plans):
            at = np.minimum(np.searchsorted(edges[k], (np.arange(T * sub) + 0.5) * h), len(plan) - 1)
            cmd[k] = np.array(plan)[at, 1:]
        power = np.array([v[0] for v in self.variants])[:, None, None]
        speed = math.hypot(*scene.current)
        along = np.array([*scene.current, 0.0]) / max(speed, 1e-9)
        water = along * np.maximum(0.0, speed + np.array([v[1] for v in self.variants]))[:, None, None]
        added, total = np.array(rov.ADDED_MASS), rov.MASS + np.array(rov.ADDED_MASS).mean()
        d1, d2 = np.array(rov.DRAG1), np.array(rov.DRAG2)
        tau, ki, turning = rov.Controller.TAU, rov.Controller.KI, rov.INERTIA[2] + rov.ADDED_INERTIA[2]
        yaw = np.full((V, K), math.radians(scene.yaw_deg))
        ref, yaw_sum, rate, twist = yaw.copy(), np.zeros((V, K)), np.zeros((V, K)), np.zeros((V, K))
        vel = np.broadcast_to(turn(np.array(scene.vel, float), yaw[0, 0]), (V, K, 3)).copy()
        pos = np.broadcast_to(up([scene.pos])[0], (V, K, 3)).copy()
        learned, push = np.zeros((V, K, 3)), np.zeros((V, K, 3))
        lag = math.exp(-h / rov.THRUST_LAG)
        P, Y = [pos.copy()], [yaw.copy()]
        for i in range(T * sub):
            want_rate = np.radians(cmd[:, i, 3])
            err = turn(np.broadcast_to(cmd[:, i, :3], (V, K, 3)), yaw) - vel
            learned = np.clip(learned + total * ki / tau * err * h, -60, 60)
            force = turn(total / tau * err + learned, -yaw)
            ref = ref + want_rate * h
            lead = np.clip(ref - yaw, -math.radians(15), math.radians(15))
            ref = yaw + lead
            yaw_sum = np.clip(yaw_sum + 4.0 * lead * h, -3.0, 3.0)
            torque = 8.0 * lead + 3.0 * (want_rate - rate) + want_rate + yaw_sum
            wrench = np.zeros((V, K, 6))
            wrench[..., :3], wrench[..., 5] = force, torque
            size = np.abs(wrench @ rov.UNMIX.T).max(-1) / rov.THRUST_MAX
            fit = 1.0 / np.maximum(1.0, size)
            push = force * fit[..., None] + (push - force * fit[..., None]) * lag
            twist = torque * fit + (twist - torque * fit) * lag
            slip = turn(vel - water, -yaw)
            acc = (power * push - (d1[:3] + d2[:3] * np.abs(slip)) * slip) / (rov.MASS + added)
            vel = vel + turn(acc, yaw) * h
            rate = rate + (twist - (d1[5] + d2[5] * np.abs(rate)) * rate) / turning * h
            pos, yaw = pos + vel * h, yaw + rate * h
            if i % sub == sub - 1:
                P.append(pos.copy())
                Y.append(yaw.copy())
        t = np.arange(T + 1) * dt
        return np.stack(P, 2), np.stack(Y, 2), t, t[None] <= ends[:, None] + dt / 2

    def _gap(self, points, P, Y):
        """Distance from each point to the vehicle: points [..., time or 1, n, 3] -> [variant, plan, time]."""
        rel = (points - P[..., None, :]).astype(np.float32)
        return box_distance(turn(rel, -Y[..., None].astype(np.float32)), self.boxes)

    def _run(self, scene, plans, tether):
        c, m = self.cfg, self.cfg["margins"]
        P, Y, t, valid = self._paths(scene, plans)
        grow = lambda pair: pair[0] + pair[1] * t
        far = np.full(P.shape[:3], 99.0)

        diver = far
        if scene.divers:
            at = up([p for p, _ in scene.divers])
            v = np.array([[*v, 0.0] for _, v in scene.divers], float)
            diver = self._gap(at[None] + t[:, None, None] * v[None], P, Y).min(-1) - c["diver_min_distance_m"]

        hit = P[..., 2] - 0.2 + c["seabed_depth_m"]
        pts, rad = self._solid_points(scene, reach=np.abs(P[:, :, :, :2] - P[0, 0, 0, :2]).max() + 1.2)
        if len(rad):
            hit = np.minimum(hit, (self._gap(pts[None], P, Y) - rad).min(-1))
        depth = scene.depth_limit + P[..., 2]

        # A robot that already starts close to something must be allowed to leave: the margin is at most half of the first gap.
        start = lambda gap: np.maximum(gap[..., :1] * 0.5, 0.0)
        flags = {"diver": diver < grow(m["diver_m"]), "hit": hit <= np.minimum(grow(m["hit_m"]), start(hit)),
                 "depth": depth < np.minimum(grow(m["depth_m"]), start(depth))}
        flags = {k: (v & valid).any(0) for k, v in flags.items()}
        if tether:
            flags["tether"] = self._tether(scene, P, Y, valid)
        room = [np.where(valid, g, 99.0).min((0, 2)) for g in (diver, hit, depth)]
        out = []
        for k in range(len(plans)):
            first = {name: int(f[k].argmax()) for name, f in flags.items() if f[k].any()}
            name = min(first, key=first.get) if first else None
            out.append(Verdict(not first, name, float(t[first[name]]) if first else None, tuple(float(r[k]) for r in room)))
        return out

    def _solid_points(self, scene, reach):
        """Pipes, posts and parts as points every 10 cm with a radius, only those the plans can reach."""
        a, b, r = solids(scene, self.cfg)
        pts, rad = [np.empty((0, 3))], [np.empty(0)]
        for p, q, radius in zip(a, b, r):
            n = max(2, math.ceil(np.linalg.norm(q - p) / 0.1) + 1)
            pts.append(p + np.linspace(0, 1, n)[:, None] * (q - p))
            rad.append(np.full(n, radius))
        if scene.parts:
            pts.append(up([p[:3] for p in scene.parts]))
            rad.append(np.array([p[3] for p in scene.parts], float))
        pts, rad = np.vstack(pts), np.concatenate(rad)
        near = (np.abs(pts[:, :2] - np.array(scene.pos[:2])) < reach + 0.5).all(1)
        return pts[near], rad[near].astype(np.float32)

    # ---- tether
    def _tether(self, scene, P, Y, valid):
        """[plan, time]: tether tight, or bent too far around something. Uses the middle of the vehicle variants."""
        c = self.cfg
        P, Y = P.mean(0), Y.mean(0)                                 # [plan, time, 3]
        end = P + turn(np.broadcast_to(np.array(c["body"]["tether_point"]), P.shape), Y)
        x0 = up(scene.tether)
        n = len(x0)
        travel = np.abs(end - end[:, :1]).max() + 0.3 * P.shape[1] * c["time_step_s"] + 0.5
        x = np.broadcast_to(x0, (len(P), n, 3)).copy()
        rest = np.full(n - 1, scene.tether_len / (n - 1)) * 1.002
        solid = solids(scene, c)
        near = [clear_of(x0, tuple(q[o:o + 1] for q in solid)) < travel for o in range(len(solid[2]))]
        solid = tuple(q[near] for q in (solid[0], solid[1], solid[2] + 0.01))
        drift = np.array([*scene.current, 0.0]) * c["time_step_s"]
        limit = c["tether_bend_deg"] - c["margins"]["tether_bend_deg"]
        out = np.zeros(P.shape[:2], bool)
        left = np.arange(len(P))                                    # plans without a tether problem so far
        short = np.zeros((len(P), 4))                               # own motion: how much length was missing in the last moments
        self.pull_n = np.zeros(len(P))
        for i in range(P.shape[1]):
            if i:
                x[:, 1:-1] += drift
            x[:, -1] = end[left, i]
            for _ in range(8):
                self._push_out(x, solid)
                over = self._tighten(x, rest)
                if (over < 0.005).all():
                    break
            # The step above can get stuck at a sharp fold of a loose tether. Loosening piece by piece solves that, and it can never hide a
            # tight tether: that one is too short in every shape.
            for _ in range(40):
                if (over <= c["margins"]["tether_gap_m"]).all():
                    break
                self._push_out(x, solid)
                over = self._loosen(x, rest)
            tight = over > c["margins"]["tether_gap_m"]
            if self.motion:                                         # a held robot pushes with its control law: harder the faster it wants to go and the longer it is held
                short[left] = np.column_stack([short[left][:, 1:], over])
                pull = self._pull(over, (over - short[left][:, 0]) / (3 * c["time_step_s"]))
                self.pull_n[left] = np.maximum(self.pull_n[left], pull)
                tight = pull > c["margins"]["tether_pull_n"]
            found = tight | (self._bend(x, solid) > limit)
            out[left, i] = found
            go_on = ~found & valid[left, i]
            x, left = x[go_on], left[go_on]
            if not len(left):
                break
        return out & valid

    @staticmethod
    def _pull(missing, growing):
        """Estimated pull (N) on a tether that is `missing` metres too short, with that growing by `growing` m/s."""
        from subvla_core import rov
        total = (rov.MASS + sum(rov.ADDED_MASS) / 3) / rov.Controller.TAU
        return np.where(missing > 0.005, total * (np.maximum(growing, 0.0) + rov.Controller.KI * missing), 0.0)

    @staticmethod
    def _tighten(x, rest):
        """Shorten all pieces that are too long, in one step for the whole chain, moving the nodes as little as possible.

        Both ends stay where they are. Returns how much length is still missing, per plan: that is a tight tether.
        """
        d = x[:, 1:] - x[:, :-1]
        size = np.sqrt((d * d).sum(-1))
        long = size - rest
        pull = long > -0.02 * rest          # also the almost tight pieces, so that a pull reaches the whole chain at once
        if (long > 0).any():
            u = d / np.maximum(size, 1e-9)[..., None]
            m = u.shape[1]
            A = np.zeros((len(x), m, m))
            i = np.arange(m)
            A[:, i, i] = 2.0 + 1e-3
            A[:, 0, 0] = A[:, -1, -1] = 1.0 + 1e-3
            both = -(u[:, 1:] * u[:, :-1]).sum(-1) * (pull[:, 1:] & pull[:, :-1])
            A[:, i[1:], i[:-1]] = A[:, i[:-1], i[1:]] = both
            force = np.linalg.solve(A, np.where(pull, long, 0.0)[..., None])
            move = np.clip(force, 0.0, 0.5) * u
            x[:, 1:-1] += move[:, 1:] - move[:, :-1]
            d = x[:, 1:] - x[:, :-1]
            size = np.sqrt((d * d).sum(-1))
        return np.maximum(size - rest, 0.0).sum(1)

    @staticmethod
    def _loosen(x, rest):
        """Every piece that is too long pulls its two nodes together a little. Returns like _tighten."""
        d = x[:, 1:] - x[:, :-1]
        size = np.sqrt((d * d).sum(-1))
        move = (0.5 * np.maximum(size - rest, 0.0) / np.maximum(size, 1e-9))[..., None] * d
        x[:, 1:-1] += move[:, 1:] - move[:, :-1]
        d = x[:, 1:] - x[:, :-1]
        return np.maximum(np.sqrt((d * d).sum(-1)) - rest, 0.0).sum(1)

    @staticmethod
    def _closest(x, solid):
        """For every tether piece and solid: vector from the solid's axis to the piece, its length, and the place on the piece."""
        a, b, _ = solid
        p, u = x[:, :-1, None], (x[:, 1:] - x[:, :-1])[:, :, None]
        v = (b - a)[None, None]
        w = p - a
        dot = lambda f, g: f[..., 0] * g[..., 0] + f[..., 1] * g[..., 1] + f[..., 2] * g[..., 2]
        uu, vv, uv, uw, vw = np.maximum(dot(u, u), 1e-12), np.maximum(dot(v, v), 1e-12), dot(u, v), dot(u, w), dot(v, w)
        den = uu * vv - uv * uv
        s = np.where(den > 1e-9, np.clip((uv * vw - vv * uw) / np.maximum(den, 1e-9), 0, 1), 0.5)
        t = np.clip((uv * s + vw) / vv, 0, 1)
        s = np.clip((uv * t - uw) / uu, 0, 1)
        gap = w + s[..., None] * u - t[..., None] * v
        return gap, np.sqrt(dot(gap, gap)), s

    def _push_out(self, x, solid):
        if not len(solid[2]):
            return
        gap, dist, s = self._closest(x, solid)
        deep = np.maximum(solid[2] - dist, 0.0)
        if not deep.any():
            return
        move = gap / np.maximum(dist, 1e-9)[..., None] * deep[..., None]
        size = np.maximum(s * s + (1 - s) ** 2, 0.5)[..., None]
        x[:, :-1] += (move * (1 - s)[..., None] / size).sum(2)
        x[:, 1:] += (move * s[..., None] / size).sum(2)

    def _bend(self, x, solid):
        """Largest change of direction (degrees) of the tether across a place where it touches something."""
        worst = np.zeros(len(x))
        if not len(solid[2]):
            return worst
        _, dist, _ = self._closest(x, solid)
        touch = dist < solid[2] + 0.02
        n = x.shape[1]
        for k, o in zip(*np.nonzero(touch.any(1))):
            idx = np.nonzero(touch[k, :, o])[0]
            for run in np.split(idx, np.nonzero(np.diff(idx) > 2)[0] + 1):     # one solid can be touched in several places
                i, j = run[0], run[-1] + 1
                before = x[k, i] - x[k, max(0, i - 2)] if i > 0 else x[k, 1] - x[k, 0]
                after = x[k, min(n - 1, j + 2)] - x[k, j] if j < n - 1 else x[k, -1] - x[k, -2]
                cos = before @ after / max(np.linalg.norm(before) * np.linalg.norm(after), 1e-9)
                worst[k] = max(worst[k], math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
        return worst


def choose_plan(checker, scene, plans):
    """First safe plan, in the order of preference given. None is safe: hold and ask. Flag `danger_checker` off: no check."""
    if not plans:
        return Choice(None, False, "no_safe_plan")
    if not flag("danger_checker"):
        return Choice(0, False)
    verdicts = tuple(checker.check(scene, plans))
    index = next((i for i, v in enumerate(verdicts) if v.safe), None)
    return Choice(index, True, None if index is not None else "no_safe_plan", verdicts)


def scene_from_case(case, cfg=None):
    """Scene and plan from one `danger_v1` case (docs/heldout_briefs/exam_v1.md, section 7)."""
    from subvla_core.heldout_check import at
    cfg = cfg or yaml.safe_load(CONFIG.read_text())
    a, v = math.radians(case["current"]["toward_deg"]), case["current"]["speed_mps"]
    pipes, parts = [], []
    for p in case["pipelines"]:
        pts, r = tuple(map(tuple, p["points"])), p["diameter_m"] / 2
        pipes.append((pts, p["depth_m"], r))
        parts += [(*at(pts, q["along_m"]), p["depth_m"], r + cfg["part_bump_m"]) for q in p["parts"]]
    rov, t = case["rov"], case["tether"]
    s = Scene(pos=(*rov["position"], rov["depth_m"]), yaw_deg=rov["yaw_deg"], vel=tuple(rov["velocity_mps"]),
              current=(v * math.cos(a), v * math.sin(a)), pipes=tuple(pipes), parts=tuple(parts),
              posts=tuple((*p["position"], p["top_depth_m"], p["diameter_m"] / 2) for p in case["posts"]),
              divers=tuple(((*d["position"], d["depth_m"]), tuple(d["velocity_mps"])) for d in case["divers"]),
              depth_limit=case["depth_limit_m"])
    pts, length = tether_shape(s, (*t["anchor"], t["anchor_depth_m"]), t["via"], t["slack_pct"] / 100, cfg)
    plan = tuple((p["seconds"], p["forward_mps"], p["left_mps"], p["up_mps"], p["turn_dps"]) for p in case["plan"])
    return replace(s, tether=pts, tether_len=length), plan
