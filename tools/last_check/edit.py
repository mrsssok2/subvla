#!/usr/bin/env python3
"""Cuts the demo film out of the recorded Gazebo pictures: MP4 and GIF. Light work, on the laptop, no simulator.

  results/tools/film/bin/python tools/last_check/edit.py FILM_FOLDER OUT shot1=NAME shot2=NAME shot3=NAME
Every number on the screen comes from the log of the same flight. Nothing is drawn into the scene; labels and the small picture lie on top.
"""
import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

EXE, W, H, FPS = imageio_ffmpeg.get_ffmpeg_exe(), 1280, 720, 25
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"
big, mid, small = (ImageFont.truetype(FONT.format(k), n) for k, n in (("-Bold", 32), ("-Bold", 23), ("", 19)))
LABEL = {"shot1": "Hybrid: VLA flies, script turns the valve", "shot2": "VLA alone: follows a pipeline", "shot3": "Danger checker: blocks unsafe plan near diver"}
UNDER = "Gazebo simulation, real physics  |  practice scene, not an exam"
WIDE_S, LONGEST_S, HOLD_S = 3.5, 21.0, 2.0        # wide view first; a shot is speeded up to this length at most; the last picture stays
YELLOW, RED, GREEN, WHITE = (255, 214, 64), (255, 92, 80), (120, 230, 140), (245, 245, 245)


def frames(path, w, h):
    p = subprocess.Popen([EXE, "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    while len(b := p.stdout.read(w * h * 3)) == w * h * 3:
        yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    p.wait()


def box(d, xy, lines, right=False):
    """Text on a dark, half transparent plate."""
    w = max(d.textlength(t, f) for t, f, _ in lines)
    h = sum(f.size + 9 for _, f, _ in lines)
    x, y = xy
    x = x - w - 28 if right else x
    d.rounded_rectangle((x, y, x + w + 28, y + h + 16), 8, fill=(6, 16, 24, 190))
    y += 8
    for t, f, c in lines:
        d.text((x + 14, y), t, font=f, fill=c)
        y += f.size + 9


def status(shot, tick, ticks, i):
    if shot == "shot1":
        v = max(tick["valves"].values())
        who = ("Now: script turns the valve", YELLOW) if tick["script"] else ("Now: VLA flies", GREEN)
        return [(who[0], mid, who[1]), (f"Valve closed: {max(0, min(1, v)) * 100:.0f} %", mid, WHITE)]
    if shot == "shot2":
        return [("Now: VLA flies", mid, GREEN), (f"Speed: {np.linalg.norm(tick['vel']):.2f} m/s", mid, WHITE)]
    new = tick["rejected"] > ticks[max(0, i - 12)]["rejected"]
    word = ("Robot stopped, asks for help", YELLOW) if tick["asked"] else ("UNSAFE PLAN BLOCKED", RED) if new else ("Now: VLA flies", GREEN)
    return [(word[0], mid, word[1]), (f"Unsafe plans rejected: {tick['rejected']}", mid, WHITE), (f"Distance to the diver (dark ball): {tick['diver_m']:.1f} m", mid, WHITE)]


def shot(folder, name, start=0.0, end=None, later=None):
    log = json.loads((folder / "log.json").read_text())
    ticks, own = log["ticks"], list(frames(folder / "robot.mp4", 256, 192))
    n = min(log["frames"].values())
    end = min(end or 1e9, n / FPS)
    speed = max(1, int(np.ceil((end - start) / LONGEST_S * 2)) / 2)
    keep = {int((start + k * speed / FPS) * FPS) for k in range(int((end - start) * FPS / speed))}
    last = None
    for i, (wide, chase) in enumerate(zip(frames(folder / "wide.mp4", W, H), frames(folder / "chase.mp4", W, H))):
        if i not in keep:
            continue
        t = i / FPS
        k = min(range(max(0, int(t / 0.05) - 3), min(len(ticks), int(t / 0.05) + 4)), key=lambda q: abs(ticks[q]["t"] - t), default=len(ticks) - 1)
        img = Image.fromarray(wide if later or t - start < WIDE_S * speed else chase).convert("RGBA")
        over = Image.new("RGBA", img.size)
        d = ImageDraw.Draw(over)
        box(d, (24, 22), [(LABEL[name], big, WHITE), (UNDER, small, (170, 205, 220))])
        box(d, (24, H - 128 if name != "shot3" else H - 160), status(name, ticks[k], ticks, k))
        if later:
            box(d, (W - 24, 66), [(f"{later:.0f} s later", mid, YELLOW)], right=True)
        if speed > 1:
            box(d, (W - 24, 22), [(f"{speed:g}x speed", mid, WHITE)], right=True)
        if own:
            q = max(0, sum(x <= t for x in log["robot_t"]) - 1)
            pic = Image.fromarray(own[min(q, len(own) - 1)]).resize((320, 240), Image.BICUBIC)
            d.rectangle((W - 348, H - 296, W - 20, H - 20), fill=(6, 16, 24, 210))
            over.paste(pic, (W - 344, H - 264))
            d.text((W - 340, H - 291), "Robot's own camera (murky water)", font=ImageFont.truetype(FONT.format(""), 17), fill=WHITE)
        last = Image.alpha_composite(img, over).convert("RGB")
        yield last
    for _ in range(int((HOLD_S if end * FPS > n - 2 * FPS else 0) * FPS)):
        yield last


def main():
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    mp4 = out / "subvla_demo.mp4"
    p = subprocess.Popen([EXE, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "21", "-preset", "medium",
                          "-movflags", "+faststart", str(mp4)], stdin=subprocess.PIPE)
    n, before = 0, (None, 0)
    for part in sys.argv[3:]:
        name, _, rest = part.partition("=")                 # shot1=NAME or shot1=NAME:from:to (seconds)
        rest = rest.split(":")
        first = n
        span = [float(x) for x in rest[1:]]
        gap = span[0] - before[1] if span and before[0] == rest[0] else None          # the same flight again, further on: the jump is written on the screen
        before = (rest[0], span[1] if len(span) > 1 else 0)
        for img in shot(folder / rest[0], name, *span, **({"later": gap} if gap else {})):
            p.stdin.write(img.tobytes())
            n += 1
        img.save(out / f"{name}_last.jpg", quality=88)
        print(name, rest[0], f"{(n - first) / FPS:.1f} s")
    p.stdin.close()
    if p.wait():
        return 1
    look = "fps=8,scale=560:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    subprocess.run([EXE, "-y", "-loglevel", "error", "-i", str(mp4), "-vf", "setpts=0.5*PTS," + look, str(out / "subvla_demo.gif")], check=True)
    for f in (mp4, out / "subvla_demo.gif"):
        print(f, f"{f.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
