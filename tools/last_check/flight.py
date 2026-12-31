"""subvla_core.worker with two extras, for tools/last_check only: it notes which step the robot starts, and with SUBVLA_FILM=folder it films the flight.

The film cameras are Gazebo's own cameras, put into the world of the film flights. They need no screen. The robot does not get their pictures. The check's flights are never filmed.
"""
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

from subvla_core import cameras, episode, pilot, vla_pilot, worker

FPS, W, H, FOV = 25, 1280, 720, math.radians(62)
BLUE = "0.03 0.13 0.18 1"               # colour of "nothing there" in the film flights. The robot's own pictures do not change: at endless distance its murky-water formula shows only water
STARTED = []


def note_starts():
    for skill, name in (("follow_pipeline", "follow"), ("find_leak", "find_leak"), ("close_valve", "close_valve")):
        def wrap(real, skill):
            def go(self, target):
                if type(self) is pilot.Pilot:           # the hybrid's grasping program is a part of a step, not a step
                    STARTED.append([skill, target])
                yield from real(self, target)
            return go
        setattr(pilot.Pilot, name, wrap(getattr(pilot.Pilot, name), skill))


def look_at(eye, spot):
    d = np.subtract(spot, eye)
    return math.atan2(-d[2], math.hypot(d[0], d[1])), math.atan2(d[1], d[0])         # pitch (down is plus), yaw


def film_world(text, eye, spot):
    """The case's world plus two cameras: `wide` stands still and sees the whole site, `chase` follows the robot."""
    out = text.replace("<background>0 0 0 1</background>", f"<background>{BLUE}</background>")
    for name in ("wide", "chase"):
        pitch, yaw = look_at(eye, spot)
        out = out.replace("</world>", f"<model name='film_{name}'><static>true</static><pose>{eye[0]:.3f} {eye[1]:.3f} {eye[2]:.3f} 0 {pitch:.4f} {yaw:.4f}</pose><link name='eye'>"
                          f"<sensor name='film_{name}' type='camera'><always_on>1</always_on><update_rate>{FPS}</update_rate><topic>/film/{name}</topic><camera><horizontal_fov>{FOV:.4f}</horizontal_fov>"
                          f"<image><width>{W}</width><height>{H}</height></image><clip><near>0.05</near><far>60</far></clip></camera></sensor></link></model></world>")
    return out


def wide_view(case):
    """A place beside and above the site, so far away that all pipelines and the robot's start are in the picture."""
    ends = np.array([(*q, -p["depth_m"]) for p in case["pipelines"] for q in p["points"]] + [(*case["rov"]["position"], -case["rov"]["depth_m"])], float)
    spot = (ends.min(0) + ends.max(0)) / 2
    way = np.array([-0.38, -0.78, 0.62])
    way /= np.linalg.norm(way)
    for far in np.arange(3, 30, 0.25):
        eye = spot + far * way
        pitch, yaw = look_at(eye, spot)
        f, r = np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), -math.sin(pitch)]), np.array([math.sin(yaw), -math.cos(yaw), 0.0])
        d = ends - eye
        ahead, limit = d @ f, 0.92 * math.tan(FOV / 2)
        if (ahead > 0.5).all() and (np.abs(d @ r) / ahead < limit).all() and (np.abs(d @ np.cross(r, f)) / ahead < limit * H / W).all():
            break
    return tuple(map(float, eye)), tuple(map(float, spot))


VIEWS = {"shot1": ((1.45, -1.45, 0.62), (0.42, 0.0, -0.22)),            # in front of the robot: arm and valve are in sight
         "shot2": ((-2.0, -2.6, 1.55), (0.7, 0.0, -0.75)),              # behind and beside: the pipeline ahead
         "shot3": ((-1.3, -4.1, 1.7), (1.4, 0.0, 0.3))}                 # from the side: robot and diver in one picture


class Chase:
    """A calm camera that keeps its place beside the robot and turns slowly with it. view: (where the camera is, what it looks at), forward / left / up from the robot."""
    def __init__(self, pos, yaw, view=None):
        self.pos, self.yaw = np.array(pos, float), yaw
        self.at, self.to = VIEWS[view or os.environ.get("SUBVLA_VIEW") or "shot2"]

    def step(self, dt, pos, yaw):
        a = 1 - math.exp(-dt / 0.8)
        self.pos += a * (np.array(pos) - self.pos)
        self.yaw += (1 - math.exp(-dt / 2.5)) * ((yaw - self.yaw + math.pi) % (2 * math.pi) - math.pi)
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        place = lambda q: self.pos + (c * q[0] - s * q[1], s * q[0] + c * q[1], q[2])
        eye, spot = place(self.at), place(self.to)
        return eye, look_at(eye, spot)


class Film:
    """Writes the pictures and a small log. mix() puts it into a simulator class."""
    def __init__(self, folder):
        self.folder, self.log, self.own, self.count = Path(folder), [], [], {"wide": 0, "chase": 0}
        for d in ("wide", "chase", "robot"):
            (self.folder / d).mkdir(parents=True, exist_ok=True)

    def picture(self, name, rgb):
        from PIL import Image
        Image.fromarray(rgb).save(self.folder / name / f"{self.count[name]:05d}.jpg", quality=95)
        self.count[name] += 1

    def robot(self, t, img):
        from PIL import Image
        Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(self.folder / "robot" / f"{len(self.own):05d}.png")
        self.own.append(round(t, 3))

    def note(self, ep):
        s, g, h = ep.sim.state(), ep.gate, getattr(ep.pilot, "hybrid", None)
        gap = min((math.dist(p, s.pos) for p, _ in ep.sim.divers()), default=None)
        self.log.append({"t": round(s.t, 3), "pos": [round(float(x), 3) for x in s.pos], "vel": [round(float(x), 3) for x in s.vel], "mode": getattr(ep, "mode", "run"), "blocked": bool(g.blocked),
                         "rejected": g.rejected, "checked": g.checked, "script": bool(h and h.script is not None) or bool(getattr(ep.pilot, "help", None) and ep.pilot.help.get("script_took_over")),
                         "asked": bool(ep.asked), "valves": {k: round(v, 3) for k, v in ep.sim.valves().items()}, "diver_m": None if gap is None else round(gap, 2)})

    def close(self):
        (self.folder / "log.json").write_text(json.dumps({"fps": FPS, "robot_t": self.own, "frames": self.count, "ticks": self.log}))


def filming(folder):
    """Changes this process only: the simulator class gets the cameras, the episode writes the log."""
    film = Film(folder)

    def gazebo(case, seed, sensors, tether):
        from subvla_core import gazebo_sim as G
        real_world, (eye, spot) = G.world, wide_view(case)
        G.world = lambda c, s=True: film_world(real_world(c, s), eye, spot)

        class Sim(G.GazeboSim):
            def __init__(self, *a):
                self.shots, self.chase, self.eye_model = {"wide": [], "chase": []}, None, None
                super().__init__(*a)
                from gz.msgs10.image_pb2 import Image
                for k in self.shots:
                    self.node.subscribe(Image, f"/film/{k}", lambda m, k=k: self._shot(k, m))

            def _shot(self, k, m):
                with self.lock:
                    self.shots[k].append(m)
                    self.lock.notify_all()

            def _find(self, ecm):
                super()._find(ecm)
                self.eye_model = self.gz.Model(self.gz.World(self.gz.world_entity(ecm)).model_by_name(ecm, "film_chase"))

            def _before(self, info, ecm):
                super()._before(info, ecm)
                if self.eye_model is None or self.steps % 5:
                    return
                yaw = math.radians(self.yaw())
                self.chase = self.chase or Chase(self.pos, yaw)
                eye, (pitch, turn) = self.chase.step(5 * G.STEP, self.pos, yaw)
                self.eye_model.set_world_pose_cmd(ecm, self.Pose(*map(float, eye), 0, float(pitch), float(turn)))

            def tick(self, cmd, seconds):
                super().tick(cmd, seconds)
                end = time.monotonic() + 20
                with self.lock:                                 # wait: every picture belongs to its moment
                    while any(not v or v[-1].header.stamp.sec + v[-1].header.stamp.nsec * 1e-9 < self.t - 1.0 / FPS - 1e-3 for v in self.shots.values()):
                        if self.t < 0.2 or not self.lock.wait(max(0.0, end - time.monotonic())):
                            break
                    new = {k: (v[:-1], v[-1:]) for k, v in self.shots.items()}
                    self.shots = {k: list(last) for k, (_, last) in new.items()}
                for k, (ready, _) in new.items():
                    for m in ready:
                        film.picture(k, np.frombuffer(m.data, np.uint8).reshape(m.height, m.width, 3))

            def image(self, name):
                img = super().image(name)
                if name == "front":
                    film.robot(self.t, img)
                return img
        return Sim(case, seed, sensors, tether)

    def toy(case, seed, sensors, tether):
        from subvla_core.toy_sim import ToySim, make_toy
        sim = make_toy(case, seed, sensors, tether)
        tick, image, n = sim.tick, sim.image, [0]

        def new_tick(cmd, seconds):
            tick(cmd, seconds)
            while n[0] < sim.t * FPS:
                n[0] += 1
                for k in ("wide", "chase"):
                    film.picture(k, np.full((H, W, 3), (20, 60 + (n[0] % 100), 80), np.uint8))

        def new_image(name):
            img = image(name)
            if name == "front":
                film.robot(sim.t, img)
            return img
        sim.tick, sim.image = new_tick, new_image
        assert isinstance(sim, ToySim)
        return sim

    old = episode.Episode.tick

    def noted(self, n):
        old(self, n)
        film.note(self)
    episode.Episode.tick = noted
    return film, gazebo, toy


def main():
    note_starts()
    toy, film = os.environ.get("SUBVLA_SIM") == "toy", None
    make = None
    if os.environ.get("SUBVLA_FILM"):
        film, gz, ty = filming(os.environ["SUBVLA_FILM"])
        make = ty if toy else gz
    elif toy:
        from subvla_core.toy_sim import make_toy as make
    try:
        worker.main(make or worker.gazebo)
    finally:
        if film:
            film.close()
    out = Path(sys.argv[1])
    d = json.loads(out.read_text())
    if "record" in d:
        d["record"]["started"] = STARTED
        out.write_text(json.dumps(d))
    sys.stdout.flush()
    os._exit(0)


assert cameras and vla_pilot
if __name__ == "__main__":
    main()
