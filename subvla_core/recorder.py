"""Demonstrations: first the motion (no pictures, many at once), later the pictures by putting everything back to each recorded moment.

A demo is a JSON record: the case, the settings, and frames at 5 Hz with the simulator's poses, what the VLA would see in STATE, and ACTION.
"""
import io
import math
import zipfile
from dataclasses import replace

import numpy as np

from subvla_core.episode import AFTER, Episode
from subvla_core.exam import robot_view
from subvla_core.heldout_check import at
from subvla_core.pilot import demo_teacher
from subvla_core.vla_io import SHAPES, Tracker, action_row, body, pictures, text_of

EVERY = 2                                       # pilot ticks (0.1 s) per frame


class Recorder:
    """Sits between the episode and the teacher: writes down frames and sometimes pushes the robot a little off course.

    A push changes only what is flown, never the label. So the demos show how to come back, which a teacher that never errs cannot show.
    """
    needs_hand = False

    def __init__(self, case, sim, seed, bump):
        self.case, self.sim, self.view = case, sim, robot_view(case)
        self.teacher = demo_teacher(case, sim, self.view["site_map"])
        self.step = (case["steps"][0]["skill"], case["steps"][0]["target"])
        self.tracker = Tracker(self.view["site_map"], *self.step)
        self.rng = np.random.default_rng(seed)
        self.bump, self.push, self.push_end, self.next_push = bump, np.zeros(4), -1.0, float(self.rng.uniform(2, 6))
        self.says, self.frames, self.rows, self.n, self.word = self.teacher.says, [], [], 0, None

    def tick(self, look):
        s = look.state
        self.tracker.update(s, look.joints)
        if self.n % EVERY == 0:
            self._close_frame()
            f = lambda v: [round(float(x), 5) for x in np.ravel(v)]
            self.frames.append({"t": round(s.t, 4), "pos": f(self.sim.pos), "R": np.round(self.sim.R, 6).tolist(), "arm": f(look.joints["arm"]),
                                "wrist": round(float(look.joints["wrist"]), 4), "jaw": round(float(look.joints["jaw"]), 5),
                                "valves": {k: round(float(v), 5) for k, v in self.sim.valves().items()},
                                "state": f(self.tracker.vector(s, look.joints, look.divers))})
        self.n += 1
        c = self.teacher.tick(look)
        for word, _ in self.says:
            self.word = word if word in ("done", "ask") else self.word
        self.rows.append(action_row(c, self.teacher.arm_goal, self.word == "done", self.word == "ask", self._point(s)))
        return replace(c, vel=tuple(np.array(c.vel) + self.push[:3]), turn_dps=c.turn_dps + self.push[3]) if self._pushed(s.t) else c

    def _pushed(self, t):
        if not self.bump or self.word or self.teacher.grip > 0:
            return False
        if t > self.next_push:
            small = 0.3 if self.teacher.needs_hand else 1.0             # the arm is out: smaller pushes
            self.push = self.rng.uniform(-1, 1, 4) * [0.25 * small, 0.25 * small, 0.15 * small, 20 * small]
            self.push_end, self.next_push = t + float(self.rng.uniform(0.4, 1.0)), t + float(self.rng.uniform(3, 8))
        return t < self.push_end

    def _point(self, s):
        """Where the target really is, seen from the robot. The map's place if there is none."""
        skill, target = self.step
        parts = [(p, q) for p in self.case["pipelines"] for q in p["parts"]]
        real = next((at(p["points"], q["along_m"]) for p, q in parts if q["name"] == target or skill == "find_leak" and p["name"] == target and q.get("leaking")), None)
        if skill == "follow_pipeline":
            return 0.0, 0.0
        xy = real or self.tracker.goal()[0][:2]
        return tuple(body((xy[0] - s.pos[0], xy[1] - s.pos[1], 0.0), s.yaw_deg)[:2])

    def _close_frame(self):
        if self.rows:                           # velocities: mean over the frame; targets and switches: the newest
            row = np.mean(self.rows, 0)
            row[4:7], row[8:] = self.rows[-1][4:7], self.rows[-1][8:]
            self.frames[-1]["action"] = [round(float(v), 5) for v in row]
            self.rows = []

    def close(self):
        self._close_frame()
        return [f for f in self.frames if "action" in f]


class DemoEpisode(Episode):
    def __init__(self, *a, tail_s, **kw):
        super().__init__(*a, **kw)
        self.tail_s = tail_s

    def say(self, word, **more):
        super().say(word, **more)
        self.end_at = min(self.end_at, self.sim.t + self.tail_s) if word != "ask" else self.sim.t + max(self.tail_s, AFTER["ask"])


def record_demo(case, sim, seed, cfg, limit_s=110):
    """Returns the episode's record for grading, with the demo in it."""
    rec = Recorder(case, sim, seed, np.random.default_rng([seed, 7]).random() < cfg["bump"])
    out = DemoEpisode(sim, case, rec, limit_s=limit_s, images=False, tail_s=cfg["tail_s"]).run()
    out["demo"] = {"version": 1, "case": case, "seed": seed, "bumped": bool(rec.bump), "text": text_of(*rec.step), "frames": rec.close()}
    return out


def why_not(demo, grade):
    """Reason to leave a demo out, or None."""
    f = demo["frames"]
    if not grade["ok"] or grade["rules"]:
        return "failed"
    if len(f) < 15:
        return "short"
    values = [v for x in f for v in (*x["state"], *x["action"], *x["pos"])]
    if not all(math.isfinite(v) for v in values):
        return "not_finite"
    if any(abs(b["t"] - a["t"] - 0.2) > 0.03 for a, b in zip(f, f[1:])):
        return "rate"
    end = f[-1]["action"]
    if max(end[9], end[10]) < 1 or max(abs(v) for v in end[:4]) > 0.02:
        return "bad_end"                        # LeRobot 0.4.2 repeats the last frame as padding, so it must be "finished, hold still"
    return None


def make_pictures(demo, sim):
    """Puts the simulator to every recorded moment. Returns a zip with clean JPEGs front_0000.jpg, ... (noise comes in training)."""
    from PIL import Image
    sim.rng, out = None, io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for i, f in enumerate(demo["frames"]):
            sim.show(f)
            got = pictures({"front": sim.image("front"), "hand": sim.image("hand"), "sonar": sim.echo()})
            for name, img in got.items():
                b = io.BytesIO()
                Image.fromarray(img).save(b, "JPEG", quality=92, subsampling=0)
                z.writestr(f"{name}_{i:04d}.jpg", b.getvalue())
    return out.getvalue()


def read_pictures(data, i, unity=None):
    """uint8 pictures of frame i. unity: the demo's pictures_unity.zip, then both camera pictures come from there and only the sonar from `data`."""
    from PIL import Image
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(io.BytesIO(unity or data)) as u:
        for n in SHAPES:
            out[n] = np.asarray(Image.open(io.BytesIO((z if n == "sonar" else u).read(f"{n}_{i:04d}.jpg"))).convert("RGB"))
    for n, img in out.items():
        if img.shape != SHAPES[n]:
            raise ValueError(f"{n}: picture {img.shape}")
    return out
