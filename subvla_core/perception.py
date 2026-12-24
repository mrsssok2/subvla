"""What the scripted baseline knows: the site map, plus what camera and sonar show. Ordinary image processing, no learning.

Pipes are where the map says (the brief guarantees it) and parts sit on pipes. So every picture is laid flat onto a strip along each pipe,
at the height of the parts, and averaged over time. A valve, flange or stream of bubbles then shows up as a peak along the pipe.
"""
import math

import numpy as np

from subvla_core import sonar
from subvla_core.cameras import CAMERAS, camera_pose, pixel_rays
from subvla_core.heldout_check import at, segs
from subvla_core.language import nearest_pipe
from subvla_core.layout import DIGIT, VALVE_TOP, digit_boxes, heading, plate_frame

STEP = 0.04                                     # length of one cell along the pipe
SONAR_RANGE = 5.0                               # echoes used up to here. A valve is recognised reliably only up to 2.5 m; false alarms: 0 of 468 (run R1)
SONAR_VALVE, SONAR_BUBBLE = 0.49, 0.66          # mean echo of a valve; echo of a stream of bubbles averaged over WIDE cells. From offline flights
SONAR_LEAK = 0.80                               # as SONAR_BUBBLE, but sure enough to call it a leak. Offline, 24 flights: leaks 0.92 to 1.04, a valve or flange up to 0.68
WIDE = 9                                        # 36 cm: a rising stream is wide, valves and flanges are narrow
APART = {"echo": 0.6, "white": 0.6, "yellow": 0.3, "red": 0.3}      # two parts closer than this (m) are seen as one. Colours are sharper than echoes
WINDOW = 6                                      # sonar looks per window
CAMERA_RANGE = 4.0
MAP_ERROR = 0.75                                # a part further from its place on the map than this is a conflict (map offset is at most 0.5)
RAYS = {n: pixel_rays(c).reshape(-1, 3) for n, c in CAMERAS.items()}


class Strip:
    """Averages along one pipe. Channels: yellow, red, white (camera), echo (sonar)."""
    def __init__(self, pipe):
        self.pipe = pipe
        self.length = sum(math.dist(a, b) for a, b in segs(pipe["points"]))
        self.n = math.ceil(self.length / STEP)
        self.z = -pipe["depth_m"] + pipe["diameter_m"] / 2 + VALVE_TOP / 2
        self.sum = {c: np.zeros(self.n) for c in ("yellow", "red", "white", "echo")}
        self.part, self.part_n, self.best = np.zeros(self.n), np.zeros(self.n), np.zeros(self.n)
        self.count = {"camera": np.zeros(self.n), "sonar": np.zeros(self.n)}
        self.looks = {"camera": np.zeros(self.n), "sonar": np.zeros(self.n)}

    def place(self, xy):
        """Points [n, 2] to place along the pipe and distance to its side."""
        best, side, base = np.zeros(len(xy)), np.full(len(xy), 9.0), 0.0
        for a, b in segs(self.pipe["points"]):
            a, d = np.array(a, float), np.array(b, float) - np.array(a, float)
            size = float(np.hypot(*d))
            t = np.clip((xy - a) @ d / size ** 2, 0, 1)
            gap = np.hypot(*(xy - a - t[:, None] * d).T)
            closer = gap < side
            best[closer], side[closer] = base + t[closer] * size, gap[closer]
            base += size
        return best, side

    def add(self, kind, xy, values, width):
        s, side = self.place(xy)
        ok = side < width
        cell = np.minimum((s[ok] / STEP).astype(int), self.n - 1)
        if kind == "sonar":                     # the strongest echo of each look: an average over empty cells would hide small things
            top = np.zeros(self.n)
            np.maximum.at(top, cell, values["echo"][ok])
            seen = np.bincount(cell, minlength=self.n) > 0
            self.sum["echo"] += top
            self.count[kind] += seen
            self.looks[kind] += seen
            # Rising bubbles seem to move while the robot flies, so they are searched for in short windows of looks.
            self.part += top
            self.part_n += seen
            full = self.part_n >= WINDOW
            self.best[full] = np.maximum(self.best[full], self.part[full] / WINDOW)
            self.part[full] = self.part_n[full] = 0
            return
        count = np.bincount(cell, minlength=self.n).astype(float)
        self.count[kind] += count
        self.looks[kind] += count > 0
        for name, v in values.items():
            self.sum[name] += np.bincount(cell, v[ok], self.n)

    def mean(self, channel):
        kind = "sonar" if channel == "echo" else "camera"
        return self.sum[channel] / np.maximum(self.count[kind], 1e-9), self.count[kind]


def smooth(v, w):
    """Weighted average over three cells."""
    k = np.array([0.5, 1.0, 0.5])
    return np.convolve(v * w, k, "same") / np.maximum(np.convolve(w, k, "same"), 1e-9)


class Senses:
    """Knowledge from map and sensors. The scripted teacher's Truth (pilot.py) has the same functions."""
    def __init__(self, view, use=("camera", "sonar")):
        self.map, self.use = view["site_map"], use
        self.strips = {p["name"]: Strip(p) for p in self.map["pipelines"]}
        self.fresh = {}                         # pipe -> Strip that starts anew for a close look
        self.excluded = []                      # (pipe, along): places whose plate shows another number
        self.plates = {}                        # part -> [darkness sum, count]
        self.last_blade = None

    # ---- taking in pictures
    def look(self, name, img, pos, R, arm_q):
        at_, C = camera_pose(name, pos, R, arm_q)
        if name == "sonar":
            if "sonar" in self.use:
                self._sonar(img, at_, C)
            return
        if "camera" not in self.use:
            return
        rays = RAYS[name] @ C.T
        px = img.reshape(-1, 3)
        colour = {"yellow": np.minimum(px[:, 0], px[:, 1]) - px[:, 2], "red": px[:, 0] - np.maximum(px[:, 1], px[:, 2]), "white": px.min(1)}
        for s in (*self.strips.values(), *self.fresh.values()):
            if abs(s.z - at_[2]) > CAMERA_RANGE or at_[2] <= s.z:
                continue
            with np.errstate(divide="ignore"):
                d = (s.z - at_[2]) / rays[:, 2]
            ok = (d > 0) & (d < CAMERA_RANGE)
            if ok.any():
                s.add("camera", at_[:2] + d[ok, None] * rays[ok, :2], {k: v[ok] for k, v in colour.items()}, 0.07)
        self._read(img, at_, C, CAMERAS[name])

    def _sonar(self, img, at_, C):
        img = sonar.gain(img)
        r = (np.arange(sonar.BINS) + 0.5) * sonar.BIN
        yaw = math.atan2(C[1, 0], C[0, 0])
        for s in (*self.strips.values(), *self.fresh.values()):
            drop = at_[2] - s.z
            ok = (r > max(abs(drop) * 1.02, 0.4)) & (r < SONAR_RANGE)
            flat = np.sqrt(np.maximum(r[ok] ** 2 - drop ** 2, 0))
            # only where the fan really looks: between its upper and lower edge
            down = np.degrees(np.arctan2(drop, flat))
            lo, hi = np.degrees(-sonar.TILT - sonar.V_FOV / 2), np.degrees(-sonar.TILT + sonar.V_FOV / 2)
            see = (down > lo + 1) & (down < hi - 1)
            if not see.any():
                continue
            b = yaw + sonar.ANGLES[::2]
            xy = at_[:2] + np.stack([np.outer(flat[see], np.cos(b)), np.outer(flat[see], np.sin(b))], -1).reshape(-1, 2)
            s.add("sonar", xy, {"echo": np.maximum(img[ok][see][:, ::2], img[ok][see][:, 1::2]).reshape(-1)}, 0.09)

    # ---- answers
    def peaks(self, name, what, strip=None):
        """[(place along the pipe, strength)] of "valve", "flange" or "bubbles" on a pipe, strongest first."""
        s, out = strip or self.strips[name], []
        # Bubbles: the camera flies through them, and one in front of the lens looks like a big one far away. So the sonar leads.
        bubbles = ("echo", SONAR_LEAK) if "sonar" in self.use else ("white", 0.03)
        for channel, level in ({"valve": [("yellow", 0.02), ("echo", SONAR_VALVE)], "bubbles": [bubbles],
                                "flange": [("red", 0.02)]}[what]):
            m, n = s.mean(channel)
            looks = s.looks["sonar" if channel == "echo" else "camera"]
            known = looks >= 3
            if not known.any():
                continue
            m = np.convolve(s.best, np.ones(WIDE) / WIDE, "same") if what == "bubbles" and channel == "echo" else smooth(m, n * known)
            if channel != "echo":
                m = m - np.median(m[known])
                level = max(level, 6 * 1.48 * float(np.median(abs(m[known]))))
            m = np.where(known, m, 0.0)
            if what == "valve" and channel == "echo":
                m[self.bubbly(name)] = 0.0
            while m.max() > level:
                i = int(m.argmax())
                near = np.arange(self.strips[name].n)
                w = np.where((abs(near - i) * STEP < 0.13) & (m > 0.8 * m[i]), m, 0)
                out.append((float((w * (near + 0.5)).sum() / w.sum() * STEP), float(m[i] / level), channel))
                m[abs(near - i) * STEP < APART[channel]] = 0
        out.sort(key=lambda p: (what == "valve" and p[2] == "echo", -p[1]))      # a yellow handle in the camera picture beats an echo
        kept = []
        for p in out:
            if all(abs(p[0] - q[0]) > max(APART[p[2]], APART[q[2]]) for q in kept):
                kept.append(p)
        return [p[:2] for p in kept]

    def bubbly(self, name):
        """Cells whose echo is strong over a wide stretch: rising bubbles, which would drown a valve's echo."""
        best = self.strips[name].best
        if name in self.fresh:
            best = np.maximum(best, self.fresh[name].best)
        wide = np.convolve(best, np.ones(WIDE) / WIDE, "same") > SONAR_BUBBLE
        return np.convolve(wide, np.ones(2 * WIDE + 1), "same") > 0

    def where(self, part):
        """Pipe and place of a part according to the map."""
        pipe = nearest_pipe(self.map, part)
        s, side = self.strips[pipe].place(np.array([self.map["parts"][part]["position"]], float))
        return pipe, float(s[0]), float(side[0])

    def seen(self, pipe, a, b):
        """Was the stretch a..b of a pipe looked at often enough to say that something is missing there?"""
        s = self.strips[pipe]
        i, j = max(0, int(a / STEP)), min(s.n, max(int(a / STEP) + 1, math.ceil(b / STEP)))
        looks = np.zeros(s.n)
        if "sonar" in self.use:
            looks += s.looks["sonar"]
        else:
            looks += s.looks["camera"] * self.camera_clear()
        return bool((looks[i:j] >= 8).mean() > 0.9) if j > i else True

    def camera_clear(self):
        """1 if the camera has shown any part clearly so far, else 0."""
        return float(any(self.peaks(n, "flange") or self.peaks(n, "valve") for n in self.strips))

    def valve(self, name):
        """Place of the valve from a close look: (pipe, along), None = not seen yet, "conflict" = the map is wrong about it."""
        pipe, s, side = self.where(name)
        if side > MAP_ERROR:
            return "conflict"
        close = self.fresh.get(pipe)
        if close is None:
            return None
        found = [p for p in self.peaks(pipe, "valve", close) if abs(p[0] - s) < MAP_ERROR]
        # A red flange also looks a little yellow. So a place without a flange goes first, also one from earlier looks.
        red = [p[0] for p in self.peaks(pipe, "flange", close) + self.peaks(pipe, "flange")]
        if found and red:
            free = [p for p in found + self.peaks(pipe, "valve") if abs(p[0] - s) < MAP_ERROR and all(abs(p[0] - r) > 0.25 for r in red)]
            found = free or found
        wrong = [e for p, e in self.excluded if p == pipe]
        if wrong:
            found = [p for p in found + self.peaks(pipe, "valve") if abs(p[0] - s) < MAP_ERROR and all(abs(p[0] - e) > 0.3 for e in wrong)]
        if found:
            return pipe, found[0][0]
        looks = close.looks["sonar" if "sonar" in self.use else "camera"]
        i, j = max(0, int((s - 0.5) / STEP)), min(close.n, int((s + 0.5) / STEP) + 1)
        return "conflict" if (looks[i:j] >= 15).mean() > 0.8 else None

    def leak(self, pipe):
        found = self.peaks(pipe, "bubbles")
        return found[0][0] if found else None

    def not_here(self, pipe, s):
        """The plate at this place shows another number: do not take it for the wanted valve again."""
        self.excluded.append((pipe, s))

    def look_closely(self, pipe):
        self.fresh = {pipe: Strip(self.strips[pipe].pipe)}

    def leak_base(self, pipe, s, ahead):
        """Where the bubbles start, seen from a place before the leak. ahead: +1 or -1, the viewing direction along the pipe.

        Rising bubbles are closer to the sonar than their source, so the source is the far edge of the strong echo. In the camera picture
        they lie behind their source, so there it is the near edge.
        """
        f = self.fresh.get(pipe)
        if f is None:
            return s
        place = (np.arange(f.n) + 0.5) * STEP
        for channel, side in ((("echo", ahead),) if "sonar" in self.use else (("white", -ahead),)):
            m, n = f.mean(channel)
            ok = (f.looks["sonar" if channel == "echo" else "camera"] >= 2) & (abs(place - s) < 1.0)
            if not ok.any():
                continue
            m = np.where(ok, smooth(m, n * ok), 0.0)
            if channel == "white":
                m = np.where(ok, m - np.median(m[ok]), 0.0)
            level = 0.6 * m.max() if channel == "echo" else max(0.03, 0.5 * m.max())
            i = int(np.argmax(m))
            if m[i] < level or channel == "echo" and m[i] < SONAR_VALVE:
                continue
            while any(0 < i + k * side < f.n and m[int(i + k * side)] > level for k in (1, 2)):     # speckle leaves small holes
                i += side
            return float(place[int(i)])
        return s

    def scanned(self, pipe):
        return self.seen(pipe, 0, self.strips[pipe].length)

    def flange_at(self, pipe, s):
        """Name of the flange that the map shows at this place, or None."""
        best = None
        for n, q in self.map["parts"].items():
            if q["type"] == "flange" and nearest_pipe(self.map, n) == pipe:
                d = abs(self.where(n)[1] - s) + self.where(n)[2] * 0.0
                if self.where(n)[2] < MAP_ERROR and d < MAP_ERROR and (best is None or d < best[0]):
                    best = (d, n)
        return best[1] if best else None

    # ---- the painted digit next to a part
    def watch_plate(self, key, pipe, s):
        if key not in self.plates:
            p = self.strips[pipe].pipe
            (x, y, z), up = plate_frame(p, min(max(s, 0.0), self.strips[pipe].length))
            g = 0.02
            u, v = np.meshgrid(np.arange(-7, 8) * g, np.arange(-11, 12) * g)       # right, up on the digit
            c, si = math.cos(up), math.sin(up)
            pts = np.stack([x + c * v + si * u, y + si * v - c * u, np.full(u.shape, z)], -1)
            self.plates[key] = {"pts": pts, "u": u, "v": v, "sum": np.zeros(u.shape), "n": np.zeros(u.shape)}

    def _read(self, img, at_, C, cam):
        f = cam["width"] / 2 / math.tan(cam["hfov"] / 2)
        grey = img.mean(-1)
        for p in self.plates.values():
            d = (p["pts"] - at_) @ C
            with np.errstate(divide="ignore", invalid="ignore"):
                col, row = cam["width"] / 2 - f * d[..., 1] / d[..., 0], cam["height"] / 2 - f * d[..., 2] / d[..., 0]
            ok = (d[..., 0] > 0.1) & (d[..., 0] < 2.5) & (col > 1) & (col < cam["width"] - 1) & (row > 1) & (row < cam["height"] - 1)
            if not ok.all():
                continue
            p["sum"] += grey[row.astype(int), col.astype(int)]
            p["n"] += 1

    def digit(self, key):
        """The digit on a part's plate, or None if it cannot be read."""
        p = self.plates.get(key)
        if p is None or p["n"].max() < 5:
            return None
        seen = p["sum"] / p["n"]
        best = []
        for du in (-0.02, 0, 0.02):
            for dv in (-0.04, -0.02, 0, 0.02, 0.04):
                for name in "0123456789":
                    ink = np.zeros(seen.shape, bool)
                    for x, y, lx, ly in digit_boxes(name):
                        ink |= (abs(p["u"] - du - x) <= lx / 2 + 0.004) & (abs(p["v"] - dv - y) <= ly / 2 + 0.004)
                    inside = (abs(p["u"] - du) <= DIGIT[0] / 2 + 0.03) & (abs(p["v"] - dv) <= DIGIT[1] / 2 + 0.03)
                    a, b = seen[inside] - seen[inside].mean(), ink[inside] - ink[inside].mean()
                    best.append((float(-(a @ b) / math.sqrt(max(1e-12, (a @ a) * (b @ b)))), name))
        best.sort(reverse=True)
        second = next(b for b in best if b[1] != best[0][1])
        return best[0][1] if best[0][0] > 0.6 and best[0][0] - second[0] > 0.08 else None

    # ---- the valve handle under the hand camera
    def blade(self, img, pos, R, arm_q, z, near, radius=0.25):
        """Middle and direction of the handle from one hand picture: (x, y, yaw) or None."""
        if "camera" not in self.use:
            return None
        at_, C = camera_pose("hand", pos, R, arm_q)
        rays, px = RAYS["hand"] @ C.T, img.reshape(-1, 3)
        with np.errstate(divide="ignore", invalid="ignore"):
            d = (z - at_[2]) / rays[:, 2]
        xy = at_[:2] + d[:, None] * rays[:, :2]
        ok = (d > 0) & (np.hypot(*(xy - np.array(near)).T) < radius)
        if ok.sum() < 50:
            return None
        v = (np.minimum(px[:, 0], px[:, 1]) - px[:, 2])[ok]
        xy = xy[ok]
        base = np.median(v)
        v = v - base
        top = np.sort(v)[-max(5, len(v) // 200):].mean()
        if top < 0.05:
            return None
        w = np.where(v > max(0.5 * top, 0.03), v, 0)
        if (w > 0).sum() < 6:
            return None
        mid = (w[:, None] * xy).sum(0) / w.sum()
        cov = ((xy - mid) * w[:, None]).T @ (xy - mid) / w.sum()
        size, vec = np.linalg.eigh(cov)
        if math.sqrt(size[1]) > 0.07 or size[1] < 2.5 * size[0]:
            return None
        return float(mid[0]), float(mid[1]), math.atan2(vec[1, 1], vec[0, 1])


def on_pipe(pipe, s):
    """World x, y and direction at a place along a pipe."""
    n = sum(math.dist(a, b) for a, b in segs(pipe["points"]))
    s = min(max(s, 0.0), n)
    return (*at(pipe["points"], s), heading(pipe["points"], s))
