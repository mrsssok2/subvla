"""HELP FROM CODE for the VLA at a valve (flag vla_arm_gate). Every result with it must say so.

The training demos never show an arm that is out in the wrong place, so the model does not notice it (docs/results/2026-12-25_vla_dev.md).
This gate finds the valve with the baseline's image processing, from the same camera and sonar pictures. It only says no: the arm stays folded, or is
folded again. It never flies the robot, never aims and never grasps.
"""
import math

import numpy as np

from subvla_core.perception import Senses, on_pipe
from subvla_core.rov import ARM_FOLDED
from subvla_core.vla_io import JAW_HOLDS, body

AHEAD, SIDE = (0.40, 0.75), 0.15                # valve from the robot (m) when the arm may go out. In the training demos 0.48 to 0.64 ahead
AHEAD_OUT, SIDE_OUT = (0.30, 0.90), 0.25        # with the arm out: outside of this for WRONG_S the arm is folded again
WRONG_S = 1.0
LOOK_FROM = 2.4                                 # m to the place on the map: from here a close look starts (sonar range 2.5 m, run R1)
OUT_DEG = 8.0                                   # a joint further than this from its folded angle: the arm is out


def folded(arm):
    return max(abs(a - b) for a, b in zip(arm, ARM_FOLDED)) <= OUT_DEG


class ArmGate:
    def __init__(self, view, use, name):
        self.know, self.name = Senses(view, use), name
        self.map_xy = view["site_map"]["parts"][name]["position"][:2]
        self.close = self.folding = False
        self.wrong_since = self.last_t = None
        self.help = {"arm_held_s": 0.0, "folded_again": 0}

    def look(self, look):
        s = look.state
        if not self.close and math.dist(self.map_xy, s.pos[:2]) < LOOK_FROM:
            self.know.look_closely(self.know.where(self.name)[0])
            self.close = True
        for name, img in look.images.items():
            self.know.look(name, img, np.array([s.pos[0], s.pos[1], -s.pos[2]]), look.joints["R"], look.joints["arm"])

    def valve_xy(self):
        """Where camera or sonar show the valve, or None."""
        spot = self.know.valve(self.name) if self.close else None
        if spot in (None, "conflict"):
            return None
        return np.array(on_pipe(self.know.strips[spot[0]].pipe, spot[1])[:2])

    def _in_reach(self, state, ahead, side):
        xy = self.valve_xy()
        if xy is None:
            return False
        d = body((xy[0] - state.pos[0], xy[1] - state.pos[1], 0.0), state.yaw_deg)
        return ahead[0] <= d[0] <= ahead[1] and abs(d[1]) <= side

    def step(self, row, state, joints):
        """The VLA's action row, with the arm kept or put back in its folded pose where it must be."""
        dt = 0.0 if self.last_t is None else min(0.5, state.t - self.last_t)
        self.last_t = state.t
        row, is_folded = row.copy(), folded(joints["arm"])
        wants_out = not folded(row[4:7])
        if self.folding:
            if not is_folded:
                row[:4], row[4:7], row[7], row[8] = 0.0, ARM_FOLDED, 0.0, -1.0
                return row
            self.folding = False
        if is_folded:
            self.wrong_since = None
            if wants_out and not self._in_reach(state, AHEAD, SIDE):
                self.help["arm_held_s"] = round(self.help["arm_held_s"] + dt, 2)
                row[4:7] = ARM_FOLDED
            return row
        if JAW_HOLDS[0] < joints["jaw"] < JAW_HOLDS[1] or self._in_reach(state, AHEAD_OUT, SIDE_OUT):
            self.wrong_since = None
            return row
        self.wrong_since = state.t if self.wrong_since is None else self.wrong_since
        if state.t - self.wrong_since >= WRONG_S:
            self.folding, self.wrong_since = True, None
            self.help["folded_again"] += 1
            row[:4], row[4:7], row[7], row[8] = 0.0, ARM_FOLDED, 0.0, -1.0
        return row
