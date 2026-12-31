"""HYBRID DEMO, not exam-tested (flag vla_script_valve, off): the VLA flies there, a script turns the valve.

As soon as the robot is within `from_m` of the valve, the baseline's own program does the rest: approach, arm, grasp, turn, check. The distance counts to the valve that camera or sonar
show, otherwise to its place on the map: closer than about 1.3 m the sonar looks over the valve, and in murky water the camera hardly shows it. A valve that is not in sight is looked for first, as the
baseline does it (from 1.6 m before its place, from both sides), and if it is not there the script asks. Same knowledge as the baseline: map, camera, sonar. Never the simulator's truth. Every result must say that the valve was turned by a script.
In the second exam it is a third controller with its own verdict (user, 2026-12-31). exam.py refuses to switch it on for the VLA alone.
"""
import math
import os

import numpy as np

from subvla_core.perception import Senses, on_pipe
from subvla_core.pilot import Pilot, wrap
from subvla_core.rov import ARM_FOLDED

CLAIM = "HYBRID DEMO, not exam-tested: the VLA flies there, a script turns the valve"
LOOK_FROM = 2.4                                 # m to the place on the map: from here camera and sonar look for the valve (sonar range 2.5 m, run R1)
SEEN_S, UNSEEN_S = 0.5, 1.5                     # in range this long, with the valve in sight or without: one odd picture must not start the script, and the sensors get a chance
FOLDED_DEG = 5.0


def distance(cfg):
    """The setting script_valve.from_m in config/vla.yaml. SUBVLA_SCRIPT_FROM_M replaces it for one development run."""
    d = float(os.environ.get("SUBVLA_SCRIPT_FROM_M") or cfg["script_valve"]["from_m"])
    if not 0.5 <= d <= 2.4:
        raise ValueError("script_valve.from_m must be 0.5 to 2.4 m")
    return d


class Grasp(Pilot):
    """The baseline's valve program, begun where the VLA left the robot. The only difference: a valve that is in sight is approached at once, without going back to the look-out point."""
    def __init__(self, know, view, name):
        super().__init__(know, view["site_map"]["pipelines"], steps=(("close_valve", name),), view=view)
        self.first = True

    def close_valve(self, name):
        self.arm_goal, spot, t0 = ARM_FOLDED, self.pos.copy(), self.o.state.t
        if max(abs(a - b) for a, b in zip(self.o.joints["arm"], ARM_FOLDED)) > FOLDED_DEG:      # the VLA had put it out: in first, a little upwards
            spot[2] += 0.25
            while max(abs(a - b) for a, b in zip(self.o.joints["arm"], ARM_FOLDED)) > FOLDED_DEG and self.o.state.t - t0 < 12:
                yield self.stay(spot)
        yield from super().close_valve(name)

    def look_for_valve(self, name, pipe, s, yaw):
        found, first, self.first = self.know.valve(name), self.first, False
        if first and found not in (None, "conflict"):
            along = on_pipe(self.pipes[found[0]], found[1])[2]
            return found, min((along, along + math.pi), key=lambda a: abs(wrap(math.degrees(a) - self.o.state.yaw_deg)))
        return (yield from super().look_for_valve(name, pipe, s, yaw))


class Hybrid:
    """Watches one valve step. While `script` is None the VLA flies."""
    def __init__(self, view, use, name, from_m):
        self.view, self.name, self.from_m, self.know = view, name, from_m, Senses(view, use)
        self.map_xy = view["site_map"]["parts"][name]["position"][:2]
        self.close, self.since, self.script = False, None, None
        self.help = {"script_from_m": from_m, "script_took_over": False}

    def look(self, look):
        s = look.state
        if self.script is not None:
            return                              # the script looks for itself, with the same eyes
        if not self.close and math.dist(self.map_xy, s.pos[:2]) < LOOK_FROM:
            self.know.look_closely(self.know.where(self.name)[0])
            self.close = True
        for name, img in look.images.items():
            self.know.look(name, img, np.array([s.pos[0], s.pos[1], -s.pos[2]]), look.joints["R"], look.joints["arm"])
        gap, seen = self.gap(s)
        self.since = None if gap > self.from_m else self.since if self.since is not None else s.t
        if self.since is not None and s.t - self.since >= (SEEN_S if seen else UNSEEN_S):
            self.script = Grasp(self.know, self.view, self.name)
            self.help |= {"script_took_over": True, "taken_at_s": round(s.t, 1), "taken_at_m": round(gap, 2), "valve_in_sight": seen}

    def gap(self, s):
        """(metres to the valve, seen from above; True if camera or sonar show it, False if that is only its place on the map)"""
        spot = self.know.valve(self.name) if self.close else None
        if spot in (None, "conflict"):
            return math.dist(self.map_xy, s.pos[:2]), False
        return math.dist(on_pipe(self.know.strips[spot[0]].pipe, spot[1])[:2], s.pos[:2]), True
