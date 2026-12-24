"""The safety layer: the last check on every command (docs/plan.md section 2, limits in config/safety.yaml).

It does not know the VLA or the danger checker and has no off switch. Order of power:
second STOP (thrusters off) > STOP (hold position) > diver > depth > tether > ask the user > the wanted command.

After a STOP the robot stays where it is, even if a diver swims towards it: STOP always wins.
"""
import math
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from subvla_core.messages import SafeCommand

ZERO = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Limits:
    diver_min_distance_m: float
    depth_max_m: float
    tether_max_m: float
    wrist_torque_max_nm: float
    margin_diver_m: float
    margin_depth_m: float
    margin_tether_m: float
    torque_fraction: float
    torque_reached: float
    brake_time_s: float
    caution_m: float
    hull_radius_m: float
    arm_radius_m: float
    diver_radius_m: float
    max_mps: float
    max_turn_dps: float
    max_arm_dps: float
    stopped_mps: float
    timeouts: dict

    PATH = Path(__file__).resolve().parents[1] / "config" / "safety.yaml"

    @classmethod
    def load(cls, path=None):
        d = yaml.safe_load(Path(path or cls.PATH).read_text())
        m = d.pop("margins")
        t = d.pop("timeouts_s")
        lim = cls(margin_diver_m=m["diver_m"], margin_depth_m=m["depth_m"], margin_tether_m=m["tether_m"],
                  torque_fraction=m["torque_fraction"], torque_reached=m["torque_reached"], brake_time_s=m["brake_time_s"], caution_m=m["caution_m"],
                  **d.pop("body"), **d.pop("speed"), timeouts=t, **d)
        values = [v for k, v in vars(lim).items() if k != "timeouts"] + list(t.values())
        if not all(finite(v) and v > 0 for v in values) or max(lim.torque_fraction, lim.torque_reached) > 1:
            raise ValueError("safety limits must be positive numbers")
        if lim.diver_min_distance_m < 2.0:
            raise ValueError("the user's rule: at least 2 m from divers")
        return lim

    def for_case(self, depth_limit_m=None, tether_limit_m=None):
        """Limits of one mission. They can only get stricter."""
        for v in (depth_limit_m, tether_limit_m):
            if v is not None and not (finite(v) and v > 0):
                raise ValueError("bad mission limit")
        return replace(self, depth_max_m=min(self.depth_max_m, depth_limit_m or self.depth_max_m),
                       tether_max_m=min(self.tether_max_m, tether_limit_m or self.tether_max_m))


# ---- small vector helpers
def finite(*vs):
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vs)


def vec_ok(v, n=3):
    return isinstance(v, (tuple, list)) and len(v) == n and finite(*v)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def clip(v, m):
    return max(-m, min(m, v))


def rotate(v, yaw_deg):
    """Body velocity to world velocity (use -yaw for the way back)."""
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return (c * v[0] - s * v[1], s * v[0] + c * v[1], v[2])


def direction(a, b):
    """Unit vector (x, y, up) from position a to position b, and the distance. Positions carry depth, so up is flipped."""
    d = (b[0] - a[0], b[1] - a[1], a[2] - b[2])
    n = math.sqrt(dot(d, d))
    return ((d[0] / n, d[1] / n, d[2] / n) if n > 1e-9 else (1.0, 0.0, 0.0)), n


def clearance(state, diver, lim):
    """Smallest free distance between the diver and any part of the robot, and the direction towards the diver."""
    best = None
    for p, radius in [(state.pos, lim.hull_radius_m)] + [(q, lim.arm_radius_m) for q in state.arm_points]:
        n, d = direction(p, diver.pos)
        gap = d - radius - lim.diver_radius_m
        if best is None or gap < best[0]:
            best = (gap, n)
    return best


def project(want, limits, max_speed):
    """Velocity closest to `want` with v.n <= m for every (n, m) and |v| <= max_speed (Dykstra's method), or None."""
    v = tuple(want)
    corr = [ZERO] * (len(limits) + 1)
    for _ in range(200):
        before = v
        for i in range(len(limits) + 1):
            y = tuple(a + b for a, b in zip(v, corr[i]))
            if i < len(limits):
                n, m = limits[i]
                over = max(0.0, dot(y, n) - m)
                v = tuple(a - over * b for a, b in zip(y, n))
            else:
                size = math.sqrt(dot(y, y))
                v = tuple(a * min(1.0, max_speed / size) for a in y) if size > 0 else y
            corr[i] = tuple(a - b for a, b in zip(y, v))
        if math.dist(before, v) < 1e-9:
            break
    ok = all(dot(v, n) <= m + 1e-3 for n, m in limits) and math.sqrt(dot(v, v)) <= max_speed + 1e-3
    return v if ok else None


class SafetyLayer:
    def __init__(self, limits):
        self.lim = limits
        self.stops = 0              # 0 = free, 1 = STOP (hold), 2 = thrusters off
        self.seen = set()           # ids of key presses already handled
        self.ask = []               # reasons; stays until the user resumes
        self.hold_at = None
        self.hold_since = None
        self.since = {}             # start times of ongoing problems

    # ---- main entry, called at every control tick
    def step(self, now, state, command, divers, *, camera_t, sonar_t, divers_t, events=(), asks=()):
        self._keys(events)          # first and on its own, so that nothing below can block a STOP
        try:
            pose_ok = self._pose_ok(now, state)
        except Exception:
            pose_ok = False
        if self.stops >= 2:
            # Only the thrusters go off. The arm keeps its angle, within the same torque limit: without any torque it swings (run R1).
            return SafeCommand("thrusters_off", thrusters_on=False, wrist_torque_cap_nm=self._cap(), reasons=("second_stop",))
        if self.stops == 1:
            return self._hold(now, state if pose_ok else None, "stop", ("stop",))
        try:
            return self._decide(now, state, command, divers, camera_t, sonar_t, divers_t, asks, pose_ok)
        except Exception:
            self._ask("internal_error")
            return self._hold(now, state if pose_ok else None, "ask", tuple(self.ask))

    def _keys(self, events):
        new = [e for e in events if e.id not in self.seen]
        self.seen.update(e.id for e in new)
        if any(e.kind == "resume" for e in new):
            self.stops, self.ask, self.since = 0, [], {}
            self._release()
        stops = sum(e.kind != "resume" for e in new)        # an unknown key counts as STOP
        if stops and self.stops == 0:
            self._release()
        self.stops = min(2, self.stops + stops)

    def _decide(self, now, state, command, divers, camera_t, sonar_t, divers_t, asks, pose_ok):
        lim, tmo = self.lim, self.lim.timeouts
        for reason in asks:
            self._ask(str(reason))
        if not pose_ok:
            self._ask("pose_lost")
            return self._hold(now, None, "ask", tuple(self.ask))
        if not self._fresh(now, camera_t, tmo["camera"]) and not self._fresh(now, sonar_t, tmo["sonar"]):
            self._ask("camera_and_sonar_lost")
        divers_ok = self._fresh(now, divers_t, tmo["divers"]) and all(vec_ok(d.pos) and vec_ok(d.vel) for d in divers)
        if not divers_ok:
            self._ask("diver_tracking_lost")
            divers = [d for d in divers if vec_ok(d.pos) and vec_ok(d.vel)]
        torque = abs(state.wrist_torque_nm)
        if torque > lim.wrist_torque_max_nm or self._lasting(
                "torque", torque >= lim.torque_reached * lim.torque_fraction * lim.wrist_torque_max_nm, now, tmo["torque_hold"]):
            self._ask("valve_too_stiff")

        cmd_ok = self._command_ok(now, command)
        if self._lasting("silent", not cmd_ok, now, tmo["silent"]):
            self._ask("controller_silent")
        moving = cmd_ok and not self.ask
        want = rotate(command.vel, state.yaw_deg) if moving else ZERO

        limits, near_diver = self._constraints(state, divers)
        vel, reasons = self._filter(want, limits)
        if moving:
            size = math.sqrt(dot(want, want))
            stuck = size > lim.stopped_mps and dot(vel, want) / size < 0.02
            if self._lasting("blocked", stuck, now, tmo["blocked"]):
                self._ask("blocked_by_" + "_and_".join(reasons or ["limits"]))
                moving = False
        if not moving:
            if math.sqrt(dot(vel, vel)) > 0.02 and any(m < 0 for _, _, m in limits):
                self._release()
                return SafeCommand("back_off", vel=rotate(vel, -state.yaw_deg), wrist_torque_cap_nm=self._cap(),
                                   reasons=tuple(self.ask + reasons))
            return self._hold(now, state, "ask" if self.ask else "hold", tuple(self.ask or ["no_command"]))
        self._release()
        freeze = near_diver
        return SafeCommand(
            "run", vel=rotate(vel, -state.yaw_deg), turn_dps=0.0 if freeze else clip(command.turn_dps, lim.max_turn_dps),
            arm_dps=ZERO if freeze else tuple(clip(a, lim.max_arm_dps) for a in command.arm_dps),
            wrist_dps=0.0 if freeze else clip(command.wrist_dps, lim.max_arm_dps), grip=clip(command.grip, 1.0),
            wrist_torque_cap_nm=self._cap(), reasons=tuple(reasons))

    # ---- limits as "speed in direction n at most m", most important first
    def _constraints(self, state, divers):
        lim, out, near = self.lim, [], False
        for d in divers:
            gap, n = clearance(state, d, lim)
            room = gap - lim.diver_min_distance_m - lim.margin_diver_m
            near |= room < lim.caution_m
            out.append(("diver", n, room / lim.brake_time_s + dot(d.vel, n)))
        out.append(("depth", (0.0, 0.0, -1.0), (lim.depth_max_m - lim.margin_depth_m - state.pos[2]) / lim.brake_time_s))
        away = state.tether_dir if state.tether_dir is not None else direction((0.0, 0.0, 0.0), state.pos)[0]
        size = math.sqrt(dot(away, away))
        away = tuple(a / size for a in away)
        out.append(("tether", away, (lim.tether_max_m - lim.margin_tether_m - state.tether_out_m) / lim.brake_time_s))
        return out, near

    def _filter(self, want, limits):
        reasons = list(dict.fromkeys(name for name, n, m in limits if dot(want, n) > m + 1e-6))
        speed = self.lim.max_mps
        # A limit may ask for more than full speed. 80 % of it is the most we ask, so that a solution exists next to other limits.
        full = [(n, max(m, -0.8 * speed)) for _, n, m in limits]
        # Limits can contradict each other. Then the less important ones first become "come no closer", then are given up.
        # All divers are equally important: if they contradict each other, the robot moves towards none of them.
        soft = [(n, max(m, 0.0)) for n, m in full]
        d = sum(name == "diver" for name, _, _ in limits)
        tries = [full[:k] + soft[k:] for k in range(len(full), d - 1, -1)]
        tries += [full[:d] + soft[d:k] for k in range(len(full) - 1, d - 1, -1)] + [soft]
        for limited in tries:
            v = project(want, limited, speed)
            if v is not None:
                return v, reasons
        return ZERO, reasons

    # ---- helpers
    def _hold(self, now, state, mode, reasons):
        """Brake first. Keep the place as soon as the robot is slow, or after a short while at the latest."""
        if self.hold_since is None:
            self.hold_since = now
        if self.hold_at is None and state is not None and (
                math.sqrt(dot(state.vel, state.vel)) < self.lim.stopped_mps
                or now - self.hold_since >= self.lim.timeouts["hold_settle"]):
            self.hold_at = tuple(state.pos)
        return SafeCommand(mode, hold_at=self.hold_at, wrist_torque_cap_nm=self._cap(), reasons=reasons)

    def _release(self):
        self.hold_at = self.hold_since = None

    def _cap(self):
        return 0.0 if "valve_too_stiff" in self.ask else self.lim.torque_fraction * self.lim.wrist_torque_max_nm

    def _ask(self, reason):
        if reason not in self.ask:
            self.ask.append(reason)

    def _lasting(self, name, problem, now, limit):
        if not problem:
            self.since.pop(name, None)
            return False
        return now - self.since.setdefault(name, now) >= limit

    @staticmethod
    def _fresh(now, t, limit):
        return finite(t) and -0.05 <= now - t <= limit

    def _pose_ok(self, now, s):
        return (s is not None and self._fresh(now, s.t, self.lim.timeouts["pose"]) and vec_ok(s.pos) and vec_ok(s.vel)
                and finite(s.yaw_deg, s.wrist_torque_nm, s.tether_out_m) and all(vec_ok(p) for p in s.arm_points)
                and (s.tether_dir is None or vec_ok(s.tether_dir) and dot(s.tether_dir, s.tether_dir) > 1e-9))

    def _command_ok(self, now, c):
        return (c is not None and self._fresh(now, c.t, self.lim.timeouts["command"]) and vec_ok(c.vel) and vec_ok(c.arm_dps)
                and finite(c.turn_dps, c.wrist_dps, c.grip))
