"""Flies with the VLA. Code splits the order into steps, the VLA does one step at a time, code checks what it claims.

Fair comparison: same order parser, map, sensors, danger checker and safety layer as the baseline. The VLA decides all motion of robot and
arm, when it is done, when to ask, and where a leak is (flag vla_arm_gate: HELP FROM CODE at a valve, vla_help.py;
flag vla_script_valve: HYBRID DEMO, a script turns the valve, vla_hybrid.py). "Done" is believed only when the robot's own motion agrees (incident 15).
"""
from collections import deque
from pathlib import Path

import numpy as np
import yaml

from subvla_core.flags import flag
from subvla_core.heldout_check import at
from subvla_core.language import nearest_pipe
from subvla_core.perception import MAP_ERROR
from subvla_core.pilot import Give, read_order
from subvla_core.messages import Command
from subvla_core.vla_help import ArmGate
from subvla_core.vla_hybrid import Hybrid, distance
from subvla_core.vla_io import ACTION, Tracker, pictures, text_of, to_command, world

CONFIG = Path(__file__).resolve().parents[1] / "config/vla.yaml"
DONE, ASK, POINT = ACTION.index("done"), ACTION.index("ask"), ACTION.index("point_forward")
STALE_S = 1.0                                   # as in config/safety.yaml: an older picture is not shown any more
GO_S, STOP_S = 1.2, 1.8                         # checked for danger: this much of a plan, then braking (as for the baseline)
SLOWER = (1.0, 0.5)


def load_config():
    return yaml.safe_load(CONFIG.read_text())


class VlaPilot:
    needs_hand = True

    def __init__(self, view, model, use=("camera", "sonar"), cfg=None):
        """model: vla_link.Client or something with the same plans()."""
        self.view, self.model, self.use, self.cfg = view, model, use, cfg or load_config()
        self.says, self.over, self.steps = [], False, None
        self.seen = {}                          # picture name -> (time, picture)
        self.tracker, self.asked_at = None, -1e9
        self.plan = self.waiting = None         # plan: (time of its first frame, [frames, actions]); waiting: the same, not yet in use
        self.candidates = None                  # fresh candidates for the danger checker (episode.py)
        self.votes = deque(maxlen=self.cfg["done_frames"])
        self.voted_at = -1e9
        self.steady, self.gated, self.gate, self.help = flag("vla_steady_still"), flag("vla_arm_gate"), None, None
        self.script_from, self.hybrid = distance(self.cfg) if flag("vla_script_valve") else None, None

    # ---- called by the episode loop
    def tick(self, look):
        s = look.state
        for name, img in look.images.items():
            if ("sonar" if name == "sonar" else "camera") in self.use:
                self.seen[name] = (s.t, img)
        if self.over:
            return Command(s.t)
        try:
            if self.steps is None:
                self.steps = list(read_order(self.view))
            return self._fly(look)
        except Give as g:
            self.over = True
            self.says.append((g.word, {"reason": g.reason}))
            return Command(s.t)

    def _fly(self, look):
        s = look.state
        if self.tracker is None:
            self.tracker = Tracker(self.view["site_map"], *self.steps[0], steady=self.steady)
            self.gate = ArmGate(self.view, self.use, self.steps[0][1]) if self.gated and self.steps[0][0] == "close_valve" else None
            if self.gate:
                self.help = self.gate.help
            self.hybrid = Hybrid(self.view, self.use, self.steps[0][1], self.script_from) if self.script_from and self.steps[0][0] == "close_valve" else None
            if self.hybrid:
                self.help = {**(self.help or {}), **self.hybrid.help}
            self.plan = self.waiting = self.candidates = None
            self.asked_at = -1e9
            self.votes.clear()
        tr = self.tracker
        tr.update(s, look.joints)
        if self.gate:
            self.gate.look(look)
        if self.hybrid:
            self.hybrid.look(look)
            if self.hybrid.script is not None:
                return self._script(look)
        if s.t - self.asked_at >= self.cfg["replan_s"] - 1e-6 and self.seen:
            self._request(look)
        if self.waiting is not None and s.t >= self.waiting[0] + self.cfg["delay_s"] - 1e-6:
            self.plan, self.waiting = self.waiting, None
        if tr.time > self.cfg["step_time_s"][tr.skill]:
            raise Give("ask", "step_took_too_long")
        if self.plan is None:
            return Command(s.t)
        row = self._row(s.t)
        if row is None:                         # the plan ran out: no new one came
            return Command(s.t)
        if s.t - self.voted_at >= 1 / self.cfg["fps"] - 1e-6:
            self.votes.append(row)
            self.voted_at = s.t
        self._ending(s)
        if self.tracker is None:
            return Command(s.t)
        if self.gate:
            row = self.gate.step(row, s, look.joints)
        return to_command(row, s.t, look.joints["arm"])

    @property
    def scripted(self):
        """True while the script flies (hybrid demo). The danger checker then looks at its commands, as it does for the baseline."""
        return self.hybrid is not None and self.hybrid.script is not None

    def _script(self, look):
        """Hybrid demo: from here on the baseline's program works at the valve. The VLA is not asked any more in this step."""
        self.help |= self.hybrid.help
        self.plan = self.waiting = self.candidates = None
        c = self.hybrid.script.tick(look)
        for word, more in self.hybrid.script.says:
            if word != "done":
                raise Give(word, more.get("reason", "script"))
            self.steps.pop(0)
            self.tracker = self.hybrid = None
            if not self.steps:
                self.over = True
                self.says.append(("done", {}))
            return Command(look.state.t)
        return c

    def _request(self, look):
        s = look.state
        fresh = {k: img for k, (t, img) in self.seen.items() if s.t - t <= STALE_S}
        out = self.model.plans(text_of(self.tracker.skill, self.tracker.target), self.tracker.vector(s, look.joints, look.divers), pictures(fresh),
                               self.cfg["plans"], 0)          # same seed every time: neighbouring plans stay alike
        if out.ndim != 3 or out.shape[0] != self.cfg["plans"] or out.shape[2] != len(ACTION) or not np.isfinite(out).all():
            raise Give("ask", "bad_model_output")
        middle = np.abs(out[:, :10, :4] - np.median(out[:, :10, :4], 0)).mean((1, 2))
        self.candidates = out[np.argsort(middle, kind="stable")]        # the most typical plan first
        self.asked_at, self.waiting = s.t, (s.t, self.candidates[0])

    def _row(self, t):
        k = (t - self.plan[0]) * self.cfg["fps"]
        i = int(k + 1e-6)
        rows = self.plan[1]
        if i >= len(rows):
            return None
        row = rows[i].copy()
        if i + 1 < len(rows):                   # smooth between frames, except the switches
            row[:8] += (k - i) * (rows[i + 1][:8] - rows[i][:8])
        return row

    # ---- the danger checker's side
    def plans_to_check(self):
        """Fresh candidates as checker plans [(seconds, forward, left, up, turn), ...], best first, then slower versions. Empty: nothing new."""
        if self.candidates is None:
            return []
        n, out = round(0.6 * self.cfg["fps"]), []
        self.versions = [(c, f) for f in SLOWER for c in self.candidates]
        for c, f in self.versions:
            rows = np.clip(c[: round(GO_S * self.cfg["fps"]), :4], [-0.5] * 3 + [-45], [0.5] * 3 + [45]) * f
            out.append((*((0.6, *map(float, rows[i:i + n].mean(0))) for i in range(0, len(rows), n)), (STOP_S, 0.0, 0.0, 0.0, 0.0)))
        return out

    def choose(self, index):
        """index into plans_to_check(), None = all dangerous."""
        self.candidates = None
        if index is None:
            self.waiting = self.plan = None
            return
        c, f = self.versions[index]
        c = c.copy()
        c[:, :4] *= f
        self.waiting = (self.asked_at, c)

    # ---- ends of a step
    def _ending(self, s):
        tr, full = self.tracker, len(self.votes) == self.votes.maxlen
        mean = np.mean(self.votes, 0)
        if full and mean[ASK] > 0.5 and mean[ASK] > mean[DONE]:
            raise Give("ask", "vla_unsure")
        done = full and mean[DONE] > 0.5
        if tr.skill == "follow_pipeline":
            done = tr.covered > 0.985 or done and tr.covered >= 0.93
        elif tr.skill == "close_valve":
            done = done and tr.turned >= self.cfg["turned_deg"]
        elif done:
            self._report(s, mean)
        if done:
            self.steps.pop(0)
            self.tracker = None
            if not self.steps:
                self.over = True
                self.says.append(("done", {}))

    def _report(self, s, mean):
        """The leak is where the VLA points, on the pipe; its name is that of the nearest flange on the map."""
        tr, site = self.tracker, self.view["site_map"]
        xy = np.array(s.pos[:2]) + world((*mean[POINT:POINT + 2], 0.0), s.yaw_deg)[:2]
        spot = at(tr.points, tr._project(xy, 0.0, tr.length))
        near = [(np.hypot(*(np.array(q["position"]) - spot)), n) for n, q in site["parts"].items()
                if q["type"] == "flange" and nearest_pipe(site, n) == tr.target]
        if not near or min(near)[0] > MAP_ERROR:
            raise Give("ask", "leak_where_the_map_shows_no_flange")
        self.says.append(("report", {"flange": min(near)[1], "position": (float(spot[0]), float(spot[1]), tr.pipe["depth_m"])}))
