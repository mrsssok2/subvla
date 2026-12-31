"""Level 5 between pilot and safety layer: looks at what the pilot wants to do, takes the first safe version, asks when there is none.

One class for the exam (episode.py) and for the live nodes (nodes.py), so that both behave the same. Behind the flag `danger_checker`.
"""
import math

import numpy as np

from subvla_core.danger import Checker, Scene, choose_plan
from subvla_core.flags import flag
from subvla_core.language import nearest_pipe
from subvla_core.layout import VALVE_TOP
from subvla_core.messages import Command

CHECK_EVERY = 10                                # ticks of 0.05 s: twice a second
GIVE_UP_S = 4.0                                 # no safe plan for this long: ask
SLOW = 0.12                                     # m/s: slower motion (arm work) is not checked
FACTORS = (1.0, 0.5, 0.25)


class PlanGate:
    def __init__(self, view):
        """view: what the robot is told (exam.robot_view): map and limits. The checker knows parts only from the map, like the robot."""
        site = view["site_map"]
        by_name = {p["name"]: p for p in site["pipelines"]}
        self.pipes = tuple((tuple(map(tuple, p["points"])), p["depth_m"], p["diameter_m"] / 2) for p in site["pipelines"])
        self.parts = tuple((*q["position"], p["depth_m"], p["diameter_m"] / 2 + VALVE_TOP)
                           for name, q in site["parts"].items() for p in [by_name[nearest_pipe(site, name)]])
        self.depth_limit, self.tether_limit = view["depth_limit_m"], view["tether_limit_m"]
        self.checker, self.on = Checker(), flag("danger_checker")
        self.checked = self.rejected = 0
        self.blocked, self.factor, self.no_plan_since = False, 1.0, None

    def step(self, c, pilot, state, divers, n, tether_nodes, current):
        """(command to pass on, True if the robot must ask for help). n: tick number. tether_nodes: function that gives the tether's shape."""
        if c is None or not self.on:
            return c, False
        scene = lambda: self.scene(state, divers, tether_nodes(), current)
        fresh = hasattr(pilot, "plans_to_check") and not getattr(pilot, "scripted", False)          # hybrid demo: a script is checked like the baseline
        if fresh:
            self._candidates(pilot, state.t, scene)
        elif n % CHECK_EVERY == 0:
            self._command(c, state.t, scene)
        if self.blocked:
            ask = state.t - self.no_plan_since > GIVE_UP_S
            return Command(c.t) if fresh else Command(c.t, arm_dps=c.arm_dps, wrist_dps=c.wrist_dps, grip=c.grip), ask
        if fresh:
            return c, False
        f = self.factor
        return Command(c.t, tuple(f * v for v in c.vel), c.turn_dps, c.arm_dps, c.wrist_dps, c.grip), False

    def _choose(self, scene, plans):
        choice = choose_plan(self.checker, scene(), plans)
        self.checked += len(plans)
        self.rejected += sum(not v.safe for v in choice.verdicts)
        return choice.index

    def _block(self, blocked, t):
        self.blocked = blocked
        self.no_plan_since = (self.no_plan_since if self.no_plan_since is not None else t) if blocked else None

    def _command(self, c, t, scene):
        """The baseline's command, looked at as a plan of 3 s next to gentler versions."""
        self.factor = 1.0
        if math.hypot(*c.vel) < SLOW:
            return self._block(False, t)
        index = self._choose(scene, [((1.2, *(f * v for v in c.vel), c.turn_dps), (1.8, 0.0, 0.0, 0.0, 0.0)) for f in FACTORS])
        self._block(index is None, t)
        self.factor = 1.0 if index is None else FACTORS[index]

    def _candidates(self, pilot, t, scene):
        """The VLA's fresh candidate plans, best first."""
        plans = pilot.plans_to_check()
        if not plans:
            return
        quick = [i for i, p in enumerate(plans) if max(math.hypot(*s[1:4]) for s in p) >= SLOW]
        index = 0
        if 0 in quick:
            choice = self._choose(scene, [plans[i] for i in quick])
            index = quick[choice] if choice is not None else next((i for i in range(len(plans)) if i not in quick), None)
        pilot.choose(index)
        self._block(index is None, t)

    def scene(self, state, divers, nodes, current):
        """What the checker is told: map, tracked divers, limits, and the tether's shape (which comes from the simulator)."""
        nodes = np.asarray(nodes, float)
        nodes = nodes[np.unique(np.linspace(0, len(nodes) - 1, min(len(nodes), 60)).astype(int))]
        yaw = math.radians(state.yaw_deg)
        vx, vy, vz = state.vel
        body = (math.cos(yaw) * vx + math.sin(yaw) * vy, -math.sin(yaw) * vx + math.cos(yaw) * vy, vz)
        reach = float(np.linalg.norm(np.diff(nodes, axis=0), axis=1).sum())
        spare = max(0.3, min(self.tether_limit - state.tether_out_m, 1.5))             # the winch gives out more when needed
        return Scene(pos=state.pos, yaw_deg=state.yaw_deg, vel=body, current=tuple(current[:2]), pipes=self.pipes, parts=self.parts,
                     divers=tuple((d.pos, d.vel[:2]) for d in divers), depth_limit=self.depth_limit,
                     tether=tuple((x, y, -z) for x, y, z in nodes.tolist()), tether_len=reach + spare)
