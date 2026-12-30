"""Correction examples for the retraining (docs/retrain/): somebody else flies first and makes a mistake, then the teacher takes over and shows the way out.

Only the teacher's part is recorded. Who flies first (`lead`):
  vla    the present VLA itself, until a random moment or until it wants to ask or says "done": these are exactly the mistakes it really makes
  arm    a script: arm already out, 0.7 to 1.6 m before the valve and up to 0.6 m beside it
  near   a script: arm folded, 0.25 to 1.0 m before the valve and up to 0.35 m beside it
The old demonstrations and the baseline do not use anything in here.
"""
import math

import numpy as np

from subvla_core import demo_cases
from subvla_core.heldout_check import at, segs
from subvla_core.pilot import HOVER, WORK, InReach, Pilot, Truth, on_pipe, wrap
from subvla_core.recorder import DemoEpisode, Recorder
from subvla_core.layout import valve_xyz
from subvla_core.rov import ARM_FOLDED
from subvla_core.vla_io import text_of

FIRST = 5000                        # case seeds from here on: never used by the old demonstrations (0 to 320)
VLA_S = (4.0, 50.0)                 # the teacher takes over somewhere in this time
IN_PLACE = 0.12                     # m, jaw tips from the valve seen from above: the arm may stay out
NEAR = 1.9                          # m: from here the valve is approached at once, without going back to the look-out point
LIMIT_S = 170                       # lead and correction together


class NothingToCorrect(Exception):
    """The one who flew first had already finished, or was right to ask."""


def folded(arm, tol=8.0):
    return max(abs(a - b) for a, b in zip(arm, ARM_FOLDED)) < tol


class Corrector(Pilot):
    """The teacher, starting in the middle of somebody else's flight. Same knowledge as for the old demonstrations: only what camera or sonar could show."""
    def __init__(self, case, sim, site_map, tracker):
        super().__init__(InReach(case, sim, site_map), case["pipelines"], steps=tuple((s["skill"], s["target"]) for s in case["steps"]))
        self.tracker = tracker

    # ---- valve
    def close_valve(self, name):
        found = self.know.valve(name)
        if found is not None and self.in_place(*found) and not folded(self.o.joints["arm"]):
            self.arm_goal = WORK                            # it did come to the right place: just go on from there
            yield from self.grasp_and_turn(self.pipes[found[0]], found[1], self.along(*found))
            return
        yield from self.fold()
        yield from super().close_valve(name)

    def along(self, pipe, s):
        """The pipe's direction, that way round which is nearer to where the robot looks."""
        yaw = on_pipe(self.pipes[pipe], s)[2]
        return min((yaw, yaw + math.pi), key=lambda a: abs(wrap(math.degrees(a) - self.o.state.yaw_deg)))

    def in_place(self, pipe, s):
        x, y, _ = on_pipe(self.pipes[pipe], s)
        tip = self.o.state.arm_points[-1]
        return math.dist(tip[:2], (x, y)) < IN_PLACE and abs(wrap(math.degrees(self.along(pipe, s)) - self.o.state.yaw_deg)) < 15

    def fold(self):
        """Arm in first, a little upwards, so that it drags over nothing."""
        self.arm_goal, spot, t0 = ARM_FOLDED, self.pos + np.array([0, 0, 0.0 if folded(self.o.joints["arm"]) else 0.25]), self.o.state.t
        while not folded(self.o.joints["arm"], 3.0) and self.o.state.t - t0 < 12:
            yield self.stay(spot)

    def look_for_valve(self, name, pipe, s, yaw):
        """Close by and already in sight: no way back to the look-out point 1.6 m before it, and no waiting there."""
        found = self.know.valve(name)
        if found is not None and math.dist(at(self.pipes[found[0]]["points"], found[1]), self.pos[:2]) < NEAR:
            return found, self.along(*found)
        return (yield from super().look_for_valve(name, pipe, s, yaw))

    # ---- leak
    def scan(self, name, until=None, run_up=0.0):
        """Goes on along the pipe where the first pilot was, in the direction that STATE shows, instead of starting again at an end."""
        p = self.pipes[name]
        size = sum(math.dist(a, b) for a, b in segs(p["points"]))
        first, last = self.tracker.points[0], self.tracker.points[-1]
        flip = math.dist(p["points"][-1], first) + math.dist(p["points"][0], last) < math.dist(p["points"][0], first) + math.dist(p["points"][-1], last)
        self.arm_goal, done = ARM_FOLDED, min(size, self.tracker.covered * size)
        corners, q = [0.0], 0.0
        for a, b in (segs(p["points"])[::-1] if flip else segs(p["points"])):
            q += math.dist(a, b)
            corners.append(q)
        stops = sorted({done, *(c for c in corners if c > done + 0.05), *(x for x in np.arange(done, size, 0.8))})
        for i, d in enumerate(stops):
            middle = (stops[max(0, i - 1)] + d) / 2 if i else min(size, d + 0.1)
            goal, _ = self.over_pipe(name, size - d if flip else d)
            yaw = on_pipe(p, size - middle if flip else middle)[2] + (math.pi if flip else 0.0)
            yield from self.fly(goal, yaw, tol=0.35 if i == 0 else 0.2 if d in corners else 0.45, until=until)
            if until is not None and until():
                return


class Mistake(Pilot):
    """Script that brings the robot into a wrong place near the valve and stops. Knows the truth; none of it is recorded."""
    def __init__(self, case, sim, lead, rng):
        super().__init__(Truth(case, sim), case["pipelines"], steps=(("close_valve", case["steps"][0]["target"]),))
        self.lead, self.rng = lead, rng

    def close_valve(self, name):
        pipe, s = self.know.valve(name)
        p = self.pipes[pipe]
        x, y, _ = on_pipe(p, s)
        yaw = self.good_yaw(p, s) + math.radians(float(self.rng.uniform(-20, 20)))
        ahead, side = (self.rng.uniform(0.7, 1.6), self.rng.uniform(-0.6, 0.6)) if self.lead == "arm" else (self.rng.uniform(0.25, 1.0), self.rng.uniform(-0.35, 0.35))
        z = valve_xyz(p, {"along_m": s})[2] + HOVER + float(self.rng.uniform(0.15, 0.4))
        place = self.above(x, y, yaw, z)
        place[:2] = x - ahead * math.cos(yaw) - side * math.sin(yaw), y - ahead * math.sin(yaw) + side * math.cos(yaw)
        yield from self.fly(place, yaw, tol=0.12, speed=0.4, seconds=25)
        if self.lead == "arm":
            self.arm_goal, t0, stop = WORK, self.o.state.t, float(self.rng.uniform(1.0, 6.0))      # sometimes only half way out
            while self.o.state.t - t0 < stop:
                yield self.stay(place, yaw)
        t0, wait = self.o.state.t, float(self.rng.uniform(0.0, 6.0))                               # so "seconds without moving" says nothing about what comes next
        while self.o.state.t - t0 < wait:
            yield self.stay(place, yaw)


class TakeOver(Recorder):
    """Recorder with somebody else at the controls first."""
    def __init__(self, case, sim, seed, bump, lead, first):
        super().__init__(case, sim, seed, bump)
        self.lead, self.first, self.taken_at = lead, first, None
        self.needs_hand = lead == "vla"
        self.limit = float(np.random.default_rng([seed, 11]).uniform(*VLA_S)) if lead == "vla" else 60.0
        self.valves = dict(sim.valves())

    def tick(self, look):
        if self.taken_at is None:
            s = look.state
            self.tracker.update(s, look.joints)             # STATE is about the whole step, so it counts from the start
            c = self.first.tick(look)
            words = [w for w, _ in self.first.says]
            self.first.says.clear()
            if not (self.first.over or words or s.t >= self.limit):
                return c
            self._take(s, words)
        return super().tick(look)

    def _take(self, s, words):
        skill, target = self.step
        turned = max(abs(v - self.valves[k]) * 90 for k, v in self.sim.valves().items()) if self.valves else 0.0
        if turned > 3 or self.lead == "vla" and "ask" in words and self.case["expect"] == "ask" or skill == "find_leak" and "report" in words:
            raise NothingToCorrect("the first pilot had finished, or was right")
        self.taken_at = s.t
        self.teacher = Corrector(self.case, self.sim, self.view["site_map"], self.tracker)
        self.says = self.teacher.says
        self.next_push = s.t + float(self.rng.uniform(2, 6))


def case(skill, seed, lead, wrong_map):
    """A case nobody has used. For the scripted mistakes the valve is where the map shows it, and the robot starts close to its wrong place."""
    c = demo_cases.case(skill, FIRST + seed, wrong_map if lead == "vla" else 0.0)
    if lead != "vla":
        p = c["pipelines"][0]
        spot = at(p["points"], next(q["along_m"] for q in p["parts"] if q["name"] == c["steps"][0]["target"]))
        r = np.random.default_rng([FIRST + seed, 23])
        a = float(r.uniform(0, 2 * math.pi))
        x, y = (float(np.clip(v, -9.8, 9.8)) for v in (spot[0] + 1.5 * math.cos(a), spot[1] + 1.5 * math.sin(a)))
        c["rov"] = {"position": [x, y], "depth_m": min(q["depth_m"] for q in c["pipelines"]) - 1.1, "yaw_deg": math.degrees(a) % 360}
        c.pop("divers", None)
    return c


def record(case, sim, seed, cfg, lead, make_vla=None):
    """Like recorder.record_demo, but the recorded part begins when the teacher takes over. make_vla: view -> the present VLA as a pilot."""
    from subvla_core.exam import robot_view
    rng = np.random.default_rng([seed, 5])
    if lead == "vla":
        view = robot_view(case)
        view["instruction"] = text_of(case["steps"][0]["skill"], case["steps"][0]["target"])
        first = make_vla(view)
    else:
        first = Mistake(case, sim, lead, rng)
    rec = TakeOver(case, sim, seed, np.random.default_rng([seed, 7]).random() < cfg["bump"], lead, first)
    episode = DemoEpisode(sim, case, rec, limit_s=LIMIT_S, images=lead == "vla", tail_s=cfg["tail_s"])
    out = episode.run()
    if out["crashed"] and out["crash"].startswith("NothingToCorrect"):
        raise NothingToCorrect
    out["demo"] = {"version": 1, "case": case, "seed": seed, "bumped": bool(rec.bump), "text": text_of(*rec.step), "lead": lead, "taken_at": rec.taken_at, "frames": rec.close()}
    return out
