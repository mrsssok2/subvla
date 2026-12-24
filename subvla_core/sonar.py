"""Light sonar: turns the echoes of a fan of rays (Gazebo's GPU lidar) into a range-bearing picture like that of an imaging sonar.

It loses the height of an echo, has speckle, blurred beams, weak echoes far away and shadows (a ray stops at the first thing it hits).
LIMIT, said in every result: geometry and assumed echo strengths, not acoustic physics.
"""
import math

import numpy as np

H_FOV, V_FOV = math.radians(120), math.radians(44)
BEAMS, ROWS = 256, 48                           # rays: left-right, up-down
TILT = math.radians(-27)                        # the fan looks down
MOUNT = (0.36, 0.0, 0.20)                       # body frame. On a small bracket: from here the folded arm is just below the fan (run R1)
R_MIN, R_MAX, BIN = 0.2, 10.0, 0.05
BINS = round(R_MAX / BIN)
NOISE = 0.02
ANGLES = np.linspace(H_FOV / 2, -H_FOV / 2, BEAMS)      # column -> bearing, left is positive


def picture(ranges, echo, rng):
    """ranges, echo: [ROWS, BEAMS], column 0 = leftmost. Returns [BINS, BEAMS] in 0..1, row 0 = closest. rng None: without speckle and noise."""
    ok = np.isfinite(ranges) & (ranges >= R_MIN) & (ranges < R_MAX)
    row = np.clip((np.where(ok, ranges, 0) / BIN).astype(int), 0, BINS - 1)
    col = np.broadcast_to(np.arange(BEAMS), ranges.shape)
    img = np.zeros((BINS, BEAMS), np.float32)
    # An echo is as strong as the strongest thing in the cell: the sonar's own gain evens out the distance.
    np.maximum.at(img, (row[ok], col[ok]), np.clip(echo[ok], 0, 1).astype(np.float32))
    img[:, 1:-1] = 0.15 * img[:, :-2] + 0.7 * img[:, 1:-1] + 0.15 * img[:, 2:]
    r = (np.arange(BINS) + 0.5) * BIN
    img *= np.exp(-0.03 * r)[:, None]
    if rng is None:
        return np.clip(img, 0, 1).astype(np.float32)
    img *= rng.gamma(4.0, 0.25, img.shape)                      # speckle: average 1, spread 50 %
    img += np.abs(rng.normal(0, NOISE * (1 + r / 5)[:, None], img.shape))
    return np.clip(img, 0, 1).astype(np.float32)


def gain(img):
    """Undo the fading with distance."""
    r = (np.arange(BINS) + 0.5) * BIN
    return img * np.exp(0.03 * r)[:, None]
