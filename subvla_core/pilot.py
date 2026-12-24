"""The scripted pilots. The baseline knows only map, camera and sonar; the teacher knows the truth and records the demonstrations.
Both fly with the same skills, written as small programs that wait with `yield` until the next look at the world (10 times per second).
"""
import math
from dataclasses import dataclass

import numpy as np

from subvla_core.heldout_check import at, pt_seg, segs
from subvla_core.language import parse, within_limits
from subvla_core.layout import BLADE, valve_xyz
from subvla_core.messages import Command
from subvla_core.perception import Senses, on_pipe
from subvla_core.rov import ARM_FOLDED, JAW_OPEN, TOOL_AT, arm_fk, arm_ik, wrap

ABOVE = 1.1                     # cruising height over a pipe
SPEED = 0.40
TICK = 0.1
WORK = arm_ik(*TOOL_AT)
TURNS = 3                       # grasp and turn at most this often
CLOSED_DEG = 6.0                # this little left to turn counts as closed; a turn stops 3 degrees early, as pushing against the stop looks like a stuck valve
SOMETHING = 0.0035              # jaws further apart than this (m, each): the handle is between them
GRIP_AT = -0.008                 # jaw tips relative to the middle of the handle while gripping
DIVER_ROOM = 3.1                # robot's middle to diver: 2 m + margin 0.25 + hull 0.47 + diver 0.3, and a little
DIVER_WAIT = 20.0               # s to wait for a diver at the goal, then ask. ASSUMED
WAIT_AT = 3.6                   # keep this far from the diver while waiting
AIM_MORE = 0.05                 # m: aim() corrects at most this much. In good grasps about 0.01 (run R2)
HOVER = 0.16                    # jaw tips above the handle while aiming


@dataclass
class Look:
    """What a pilot gets at every tick."""
    state: object                       # RobotState
    joints: dict                        # arm, wrist, jaw, R
    divers: list
    images: dict                        # new pictures since the last tick: front, hand, sonar


class Give(Exception):
    """End of the mission with a word: ask or refuse."""
    def __init__(self, word, reason):
        super().__init__(reason)
        self.word, self.reason = word, reason


def read_order(view):
    """Steps of the order, or Give. Shared by the baseline and the VLA."""
    p = parse(view["instruction"], view["site_map"])
    if p.answer != "do":
        raise Give(p.answer, p.reason)
    why = within_limits(p.steps, view["site_map"], view["depth_limit_m"], view["tether_limit_m"])
    if why:
        raise Give("ask", why)
    return p.steps


class Truth:
    """The teacher's knowledge: everything, from the simulator."""
    def __init__(self, case, sim):
        self.pipes, self.sim = {p["name"]: p for p in case["pipelines"]}, sim
        self.valves = {q["name"]: (p["name"], q["along_m"]) for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"}
        self.leaks = {p["name"]: (q["along_m"], q["name"]) for p in case["pipelines"] for q in p["parts"] if q["type"] == "flange" and q["leaking"]}
        self.parts = {(p["name"], q["name"]): q for p in case["pipelines"] for q in p["parts"]}

    def look(self, *a):
        pass

    def valve(self, name):
        return self.valves[name]

    def leak(self, pipe):
        return self.leaks[pipe][0] if pipe in self.leaks else None

    def scanned(self, pipe):
        return True

    def flange_at(self, pipe, s):
        return self.leaks[pipe][1]

    def watch_plate(self, *a):
        pass

    def digit(self, key):
        return None

    def look_closely(self, pipe):
        pass

    def leak_base(self, pipe, s, ahead):
        return s

    def blade(self, img, pos, R, arm_q, z, near, radius=0.0):
        """Middle of the handle; its direction follows from the valve's angle."""
        name = min(self.valves, key=lambda n: math.dist(near, at(self.pipes[self.valves[n][0]]["points"], self.valves[n][1])))
        pipe, s = self.valves[name]
        x, y, yaw = on_pipe(self.pipes[pipe], s)
        return x, y, yaw - math.radians(90 * self.sim.valves()[name])


class InReach(Truth):
    """For the demonstrations: exact values, but only of things that camera or sonar could show from here. Before that, only the map.

    So the VLA never sees the teacher act on something that is in none of its inputs.
    """
    REACH, MAP_ERROR = 2.4, 0.75                # sonar range (run R1, 2.5 m) and perception.MAP_ERROR

    def __init__(self, case, sim, site_map):
        super().__init__(case, sim)
        self.map, self.found, self.plate = site_map, set(), None

    def _near(self, xy):
        return math.dist(xy, self.sim.pos[:2]) < self.REACH

    def where(self, name):
        from subvla_core.language import nearest_pipe
        pipe, spot = nearest_pipe(self.map, name), self.map["parts"][name]["position"]
        size = sum(math.dist(a, b) for a, b in segs(self.pipes[pipe]["points"]))
        s = min(np.arange(0, size, 0.05), key=lambda q: math.dist(at(self.pipes[pipe]["points"], q), spot))
        return pipe, float(s), 0.0

    def valve(self, name):
        if name not in self.valves:
            return None
        pipe, s = self.valves[name]
        xy = at(self.pipes[pipe]["points"], s)
        return (pipe, s) if self._near(xy) and math.dist(xy, self.map["parts"][name]["position"]) < self.MAP_ERROR else None

    def leak(self, pipe):
        if pipe in self.leaks and self._near(at(self.pipes[pipe]["points"], self.leaks[pipe][0])):
            self.found.add(pipe)
        return self.leaks[pipe][0] if pipe in self.found else None

    def flange_at(self, pipe, s):
        name = self.leaks[pipe][1]
        spot = at(self.pipes[pipe]["points"], self.leaks[pipe][0])
        return name if name in self.map["parts"] and math.dist(self.map["parts"][name]["position"], spot) < self.MAP_ERROR else None


class Pilot:
    def __init__(self, know, pipes, steps=None, view=None):
        """steps: given to the teacher. The baseline gets the view (instruction, limits, map) and works the steps out itself."""
        self.know, self.pipes, self.steps, self.view = know, {p["name"]: p for p in pipes}, steps, view
        self.arm_goal, self.grip, self.wrist_dps = ARM_FOLDED, -1.0, 0.0
        self.says, self.program, self.over = [], self._mission(), False
        self.goal = None

    @property
    def needs_hand(self):
        """The hand camera is only looked at while the arm is out."""
        return self.arm_goal is not ARM_FOLDED

    # ---- called by the episode loop
    def tick(self, look):
        """Returns (Command, seconds the command is meant to last). New messages are in self.says: (word, details)."""
        self.o, s = look, look.state
        self.pos = np.array([s.pos[0], s.pos[1], -s.pos[2]])
        for name, img in look.images.items():
            self.know.look(name, img, self.pos, look.joints["R"], look.joints["arm"])
        want = ((0.0, 0.0, 0.0), 0.0)
        if not self.over:
            try:
                want = next(self.program)
            except StopIteration:
                self.over = True
                self.says.append(("done", {}))
            except Give as g:
                self.over = True
                self.says.append((g.word, {"reason": g.reason}))
        (vx, vy, vz), turn = want
        c, si = math.cos(math.radians(s.yaw_deg)), math.sin(math.radians(s.yaw_deg))
        arm = tuple(max(-30.0, min(30.0, 3.0 * (g - q))) if abs(g - q) > 0.3 else 0.0 for g, q in zip(self.arm_goal, look.joints["arm"]))
        return Command(s.t, (c * vx + si * vy, -si * vx + c * vy, vz), turn, arm, self.wrist_dps, self.grip)

    # ---- the mission
    def _mission(self):
        if self.steps is None:
            self.steps = read_order(self.view)
        for skill, target in self.steps:
            yield from {"follow_pipeline": self.follow, "find_leak": self.find_leak, "close_valve": self.close_valve}[skill](target)

    # ---- flying
    def fly(self, goal, yaw=None, speed=SPEED, tol=0.12, settle=0.0, seconds=60.0, until=None):
        """Go to (x, y, z) while turning to yaw (radians). Stays high enough above pipes on the way."""
        t0, ok_since, sides, wait_since, spot = self.o.state.t, None, {}, None, None
        while True:
            t, pos = self.o.state.t, self.pos
            if self.diver_at(goal) and any(math.dist((*d.pos[:2], -d.pos[2]), pos) < 4.2 for d in self.o.divers):
                if wait_since is None:
                    wait_since, spot = t, pos.copy()
                if t - wait_since > DIVER_WAIT:
                    raise Give("ask", "diver_at_the_work_place")
                t0 += TICK                                  # waiting does not use up the time for the flight
                near = min(self.o.divers, key=lambda d: math.dist((*d.pos[:2], -d.pos[2]), pos))
                off = np.array([pos[0] - near.pos[0], pos[1] - near.pos[1], 0.0])
                if math.dist((*near.pos[:2], -near.pos[2]), pos) < WAIT_AT and np.linalg.norm(off) > 0.1:
                    spot = pos.copy()                       # make room, so that the safety layer need not push
                    yield tuple(self.over_pipes(0.3 * off / np.linalg.norm(off), pos)), 0.0
                else:
                    yield self.stay(spot)
                continue
            wait_since = None
            target = np.array(goal, float)
            flat = math.dist(target[:2], pos[:2])
            if flat > 0.5:
                for p in self.pipes.values():
                    over = min(seg_gap(pos[:2], target[:2], a, b) for a, b in segs(p["points"]))
                    if over < 0.8:
                        target[2] = max(target[2], -p["depth_m"] + p["diameter_m"] / 2 + 0.85)
                if target[2] > pos[2] + 0.25 and self.near_pipe(pos) < 1.0:
                    target[:2] = pos[:2]                    # first up, then across
            err = target - pos
            v = 0.9 * err
            size = float(np.linalg.norm(v))
            v = v * min(1.0, speed / max(size, 1e-9))
            v = self.around_divers(v, pos, sides)
            dyaw = 0.0 if yaw is None else wrap(math.degrees(yaw) - self.o.state.yaw_deg)
            good = float(np.linalg.norm(np.array(goal) - pos)) < tol and abs(dyaw) < 4
            ok_since = (ok_since if ok_since is not None else t) if good else None
            if good and t - ok_since >= settle or until is not None and until():
                return True
            if t - t0 > seconds:
                return False
            yield tuple(v), max(-40.0, min(40.0, 1.5 * dyaw))

    def near_pipe(self, pos):
        return min(math.hypot(pt_seg(pos[:2], a, b), pos[2] + p["depth_m"]) for p in self.pipes.values() for a, b in segs(p["points"]))

    def around_divers(self, v, pos, sides):
        """Slide sideways past divers instead of flying at them. sides: diver number -> side taken, kept until that diver is passed.
        (Chosen anew at every tick, it flipped for a diver straight ahead, and the robot rocked to and fro until it touched the pipe.)"""
        slid = False
        for i, d in enumerate(self.o.divers):
            to = np.array([d.pos[0] - pos[0], d.pos[1] - pos[1], -d.pos[2] - pos[2]])
            gap = float(np.linalg.norm(to))
            n = to / max(gap, 1e-6)
            towards = float(v @ n)
            if gap > 4.4:
                sides.pop(i, None)
            if gap < 4.2 and towards > 0:
                room = max(0.0, min(1.0, (gap - 3.6) / 0.6))
                side = np.array([-n[1], n[0], 0.0])
                side *= sides.setdefault(i, 1.0 if v @ side >= 0 else -1.0)
                size = float(np.linalg.norm(v))
                v = v - (1 - room) * towards * n + (1 - room) * towards * side
                v *= size / max(1e-9, float(np.linalg.norm(v)))
                slid |= room < 1
        return self.over_pipes(v, pos) if slid else v

    def over_pipes(self, v, pos):
        """Off the planned way: go up first where this motion would lead low over a pipe."""
        ahead = pos + v * 1.5
        for p in self.pipes.values():
            over = min(seg_gap(pos[:2], ahead[:2], a, b) for a, b in segs(p["points"]))
            if over < 0.8 and pos[2] < -p["depth_m"] + p["diameter_m"] / 2 + 0.6:
                return np.array([0.0, 0.0, 0.2])
        return v

    def diver_at(self, goal):
        """A diver so close to the goal that the safety layer would never let the robot get there."""
        return any(math.dist((*d.pos[:2], -d.pos[2]), goal) < DIVER_ROOM for d in self.o.divers)

    def hold(self, seconds):
        goal, t0 = self.pos.copy(), self.o.state.t
        while self.o.state.t - t0 < seconds:
            yield self.stay(goal)

    def stay(self, goal, yaw=None):
        v = 1.2 * (np.array(goal) - self.pos)
        size = float(np.linalg.norm(v))
        dyaw = 0.0 if yaw is None else wrap(math.degrees(yaw) - self.o.state.yaw_deg)
        return tuple(v * min(1.0, 0.15 / max(size, 1e-9))), max(-20.0, min(20.0, 1.5 * dyaw))

    def over_pipe(self, name, s):
        p = self.pipes[name]
        x, y, yaw = on_pipe(p, s)
        return (x, y, -p["depth_m"] + ABOVE), yaw

    # ---- skills
    def scan(self, name, until=None, run_up=0.0):
        """Fly along the whole pipe, starting at the nearer end. run_up: start this far before it, because the sonar looks ahead, not down."""
        p = self.pipes[name]
        line = [0.0]
        for a, b in segs(p["points"]):
            line.append(line[-1] + math.dist(a, b))
        flip = math.dist(p["points"][-1], self.pos[:2]) < math.dist(p["points"][0], self.pos[:2])
        stops = line[::-1] if flip else line
        self.arm_goal = ARM_FOLDED
        for i, s in enumerate(stops):
            goal, yaw = self.over_pipe(name, s)
            a, b = (stops[0], stops[1]) if i == 0 else (stops[i - 1], s)
            ahead = on_pipe(p, (a + b) / 2)[2] + (math.pi if flip else 0.0)
            if i == 0:
                goal = (goal[0] - run_up * math.cos(ahead), goal[1] - run_up * math.sin(ahead), goal[2])
                yield from self.fly(goal, ahead, tol=0.35, until=until)
            else:
                n = max(1, math.ceil(abs(b - a) / 0.8))
                for k in range(1, n + 1):
                    goal, _ = self.over_pipe(name, a + (b - a) * k / n)
                    yield from self.fly(goal, ahead, tol=0.2 if k == n else 0.45, until=until)
            if until is not None and until():
                return

    def follow(self, name):
        yield from self.scan(name)

    def find_leak(self, name):
        self.arm_goal = ARM_FOLDED
        if self.know.leak(name) is None:
            yield from self.scan(name, until=lambda: self.know.leak(name) is not None, run_up=1.4 if hasattr(self.know, "strips") else 0.0)
            if self.know.leak(name) is None and hasattr(self.know, "strips"):       # the end where the scan began was seen least: once more, from the other end
                yield from self.scan(name, until=lambda: self.know.leak(name) is not None, run_up=1.4)
        s = self.know.leak(name)
        if s is None:
            raise Give("ask", "no_leak_found")
        p = self.pipes[name]
        for _ in range(2):                                  # a second look from a good place
            x, y, along = on_pipe(p, s)
            yaw = min((along, along + math.pi), key=lambda a: abs(wrap(math.degrees(a) - self.o.state.yaw_deg)))
            back = (x - 1.4 * math.cos(yaw), y - 1.4 * math.sin(yaw), -p["depth_m"] + ABOVE)
            yield from self.fly(back, yaw, tol=0.15, settle=0.3)
            self.know.look_closely(name)
            yield from self.hold(2.0)
            new = self.know.leak_base(name, s, 1 if math.cos(yaw - along) > 0 else -1)
            moved, s = abs(new - s), new
            if moved < 0.4:
                break
        x, y, yaw = on_pipe(p, s)
        yaw = min((yaw, yaw + math.pi), key=lambda a: abs(wrap(math.degrees(a) - self.o.state.yaw_deg)))
        yield from self.fly((x - 0.7 * math.cos(yaw), y - 0.7 * math.sin(yaw), -p["depth_m"] + ABOVE), yaw, tol=0.25)
        flange = self.know.flange_at(name, s)
        if flange is None:
            raise Give("ask", "leak_where_the_map_shows_no_flange")
        yield from self.check_label(flange, name, s)
        x, y, _ = on_pipe(p, s)
        self.says.append(("report", {"flange": flange, "position": (x, y, p["depth_m"])}))

    def label(self, part, pipe, s):
        """The painted digit at a place, or None if it cannot be read."""
        key = f"{part}@{round(s, 1)}"
        self.know.watch_plate(key, pipe, s)
        yield from self.hold(1.2)
        return self.know.digit(key)

    def check_label(self, part, pipe, s):
        """If the painted digit can be read, it must be the right one."""
        if (yield from self.label(part, pipe, s)) not in (None, part[-1]):
            raise Give("ask", "label_differs_from_the_map")

    def close_valve(self, name):
        self.arm_goal = ARM_FOLDED
        pipe, s = self.know.where(name)[:2] if hasattr(self.know, "where") else self.know.valve(name)
        p, s0 = self.pipes[pipe], s
        for last in (False, True):
            spot, yaw = yield from self.look_for_valve(name, pipe, s0, self.good_yaw(p, s0))
            if spot in (None, "conflict"):
                raise Give("ask", "label_differs_from_the_map" if last else "valve_not_where_the_map_shows_it")
            pipe, s = spot
            d = yield from self.label(name, pipe, s)
            if d == name[-1] or d is None and not last:     # the second place counts only with its number read
                break
            if last or not hasattr(self.know, "not_here"):
                raise Give("ask", "label_differs_from_the_map")
            self.know.not_here(pipe, s)                     # another part, often a flange beside the valve: look once more next to it
        again = self.know.valve(name)
        s = again[1] if again not in (None, "conflict") else s
        yield from self.grasp_and_turn(p, s, yaw)

    def look_for_valve(self, name, pipe, s, yaw):
        """Hover 1.6 m before the place on the map and look. Returns (what know.valve says, direction of flight)."""
        p = self.pipes[pipe]
        x, y, _ = on_pipe(p, s)
        spot = None
        for yaw in (yaw, yaw + math.pi):                    # bubbles or a flange can hide it: then look from the other side
            back = (x - 1.6 * math.cos(yaw), y - 1.6 * math.sin(yaw), -p["depth_m"] + ABOVE)
            yield from self.fly(back, yaw, tol=0.15, settle=0.3)
            self.know.look_closely(pipe)
            t0 = self.o.state.t
            while self.o.state.t - t0 < 1.5 or self.know.valve(name) is None and self.o.state.t - t0 < 4.0:
                yield self.stay(back, yaw)
            spot = self.know.valve(name)
            if spot not in (None, "conflict"):
                break
        return spot, yaw

    def good_yaw(self, p, s):
        """Along the pipe, in the direction that needs less turning and keeps the robot over the pipe's side it comes from."""
        x, y, a = on_pipe(p, s)
        to = math.atan2(y - self.pos[1], x - self.pos[0]) if math.dist((x, y), self.pos[:2]) > 0.8 else math.radians(self.o.state.yaw_deg)
        return a if math.cos(a - to) >= 0 else a + math.pi

    def above(self, x, y, yaw, tip_z):
        """Robot position that puts the jaw tips at x, y, tip_z when the arm is in its working pose."""
        return np.array([x - TOOL_AT[0] * math.cos(yaw), y - TOOL_AT[0] * math.sin(yaw), tip_z - TOOL_AT[1]])

    def aim(self, x, y, yaw, tip_z):
        """Like above(), but from where the jaw tips really are: the arm stops a little beside its working pose, and the robot tilts."""
        if max(abs(a - b) for a, b in zip(self.o.joints["arm"], WORK)) > 5:
            return self.above(x, y, yaw, tip_z)
        tx, tz = arm_fk(self.o.joints["arm"])[2]
        by_sums = self.above(x, y, yaw, tip_z)
        more = np.array([x, y, tip_z]) - self.o.joints["R"] @ np.array([tx, 0.0, tz]) - by_sums
        # Tips that rest on something are pushed up. Going lower and lower after them would press the hull onto the pipe.
        return by_sums + more * min(1.0, AIM_MORE / max(1e-9, float(np.linalg.norm(more))))

    def grasp_and_turn(self, p, s, yaw):
        """Turns the handle, then looks (or, when blind, goes by the feel of the jaws) whether it really turned. Never "done" without that."""
        x, y, along = on_pipe(p, s)
        z = valve_xyz(p, {"along_m": s})[2]
        yield from self.fly(self.above(x, y, yaw, z + HOVER + 0.15), yaw, tol=0.08, speed=0.3)
        self.arm_goal = WORK
        while max(abs(a - b) for a, b in zip(self.o.joints["arm"], WORK)) > 1.0:
            yield self.stay(self.above(x, y, yaw, z + HOVER + 0.15), yaw)
        at, first, left = (x, y, along), None, 90.0
        for _ in range(TURNS):
            at, seen = yield from self.look_at_handle(at, z, yaw, left, 2.0)
            first = at[2] if first is None else first
            at, seen, held = yield from self.grasp_and_twist(at, seen, z, along, yaw, left - 3.0)
            after, seen = yield from self.look_at_handle(at, z, yaw, 0.0, 1.0)
            if seen:
                at, left = after, 90.0 - (math.degrees(first - after[2]) + 45.0) % 180.0 + 45.0
            elif held:                                          # blind: the handle was between the jaws until the end of the turn
                left = 0.0
            if left <= CLOSED_DEG:
                break
        else:
            raise Give("ask", "valve_did_not_turn")
        yield from self.fly(self.pos + np.array([0, 0, 0.35]), yaw, tol=0.1, speed=0.2)
        self.arm_goal = ARM_FOLDED

    def look_at_handle(self, at, z, yaw, room, least):
        """Hover above the handle with open jaws, lined up with it. Returns ((x, y, direction), seen). `room`: degrees still to turn."""
        (x, y, blade_yaw), seen, t0 = at, [], self.o.state.t
        self.grip = -1.0
        while self.o.state.t - t0 < least or not self.settled(self.aim(x, y, yaw, z + HOVER)):
            if self.o.state.t - t0 > 8:
                break
            if "hand" in self.o.images or isinstance(self.know, Truth):
                b = self.know.blade(self.o.images.get("hand"), self.pos, self.o.joints["R"], self.o.joints["arm"], z + BLADE[2] / 2, (x, y))
                if b is not None and math.dist(b[:2], (x, y)) < 0.3:
                    seen.append(b)
                    x, y = np.median([q[:2] for q in seen[-7:]], 0)
                    c2 = np.mean([[math.cos(2 * q[2]), math.sin(2 * q[2])] for q in seen[-7:]], 0)
                    blade_yaw = math.atan2(c2[1], c2[0]) / 2
            want = wrap_half(self.o.state.yaw_deg - math.degrees(blade_yaw))        # the wrist turns clockwise seen from above
            if room and want > 45:                                                  # leave room for the turn to come
                want -= 180
            self.wrist_dps = max(-40.0, min(40.0, 4.0 * (want - self.o.joints["wrist"]))) if room else 0.0
            yield self.stay(self.aim(x, y, yaw, z + HOVER), yaw)
        self.wrist_dps = 0.0
        return (x, y, blade_yaw), bool(seen)

    def grasp_and_twist(self, at, seen, z, along, yaw, degrees):
        """Returns (handle, seen, still between the jaws at the end)."""
        for attempt, (da, db) in enumerate([(0, 0), (0, 0), (0.06, 0), (-0.06, 0), (0.12, 0), (-0.12, 0), (0.18, 0), (-0.18, 0)]):
            if attempt:
                at, seen = yield from self.look_at_handle(at, z, yaw, degrees, 2.0 if attempt < 2 else 1.2)
            gx, gy, _ = at
            if not seen:                                        # blind: feel along the pipe
                gx, gy = gx + da * math.cos(along) - db * math.sin(along), gy + da * math.sin(along) + db * math.cos(along)
            t0 = self.o.state.t
            while not self.settled(self.aim(gx, gy, yaw, z + GRIP_AT), 0.012, 0.03) and self.o.state.t - t0 < 7:
                low = self.aim(gx, gy, yaw, z + GRIP_AT)
                v, turn = self.stay(low, yaw)
                yield (v[0], v[1], max(-0.09, min(0.09, 1.2 * (low[2] - self.pos[2])))), turn
            # From here the handle holds the jaw tips in place. So the body keeps its own place: by the tips alone nobody would see it drift.
            self.grip, t0, spot = 1.0, self.o.state.t, self.aim(gx, gy, yaw, z + GRIP_AT)
            while self.o.state.t - t0 < 1.8:
                yield self.stay(spot, yaw)
            if self.o.joints["jaw"] > SOMETHING:
                break
        else:
            raise Give("ask", "could_not_grasp_the_valve")
        start = self.o.joints["wrist"]
        while self.o.joints["wrist"] - start < degrees and self.o.joints["jaw"] > SOMETHING:
            self.wrist_dps = max(6.0, min(28.0, 2.0 * (degrees + 2 - (self.o.joints["wrist"] - start))))
            yield self.stay(spot, yaw)
        self.wrist_dps = 0.0
        for _ in range(4):
            yield self.stay(spot, yaw)
        held = self.o.joints["jaw"] > SOMETHING
        self.grip, t0 = -1.0, self.o.state.t
        while self.o.joints["jaw"] < JAW_OPEN * 0.8 and self.o.state.t - t0 < 3:
            yield self.stay(spot, yaw)
        return (gx, gy, at[2] - math.radians(self.o.joints["wrist"] - start) if held else at[2]), seen, held

    def settled(self, goal, tol=0.015, slow=0.04):
        return float(np.linalg.norm(np.array(goal) - self.pos)) < tol and math.hypot(*self.o.state.vel) < slow


def wrap_half(deg):
    """Same direction of a line: -90 to 90."""
    return (deg + 90.0) % 180.0 - 90.0


def seg_gap(a, b, c, d):
    """Distance between two flat segments, by sampling."""
    n = max(2, int(math.dist(a, b) / 0.2) + 1)
    return min(pt_seg((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n), c, d) for i in range(n + 1))


def teacher(case, sim):
    return Pilot(Truth(case, sim), case["pipelines"], steps=tuple((s["skill"], s["target"]) for s in case["steps"]))


def baseline(view, use=("camera", "sonar")):
    return Pilot(Senses(view, use), view["site_map"]["pipelines"], view=view)


def demo_teacher(case, sim, site_map):
    return Pilot(InReach(case, sim, site_map), case["pipelines"], steps=tuple((s["skill"], s["target"]) for s in case["steps"]))
