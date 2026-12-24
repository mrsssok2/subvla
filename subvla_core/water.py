"""Murky water for camera images. The Unity shader (block A7) must give the same values.

Light from an object fades with distance, each colour at its own speed, and haze in the colour of the water is added:
    seen = true * exp(-fade * d) + water * (1 - exp(-haze * d))
Green fades so that 2 % of the contrast is left at `visibility_m` (Koschmieder's rule for "barely visible").
The factors for red and blue are ASSUMED, for greenish coastal water.
"""
import numpy as np

FACTOR = np.array([1.6, 1.0, 1.15])             # fading of red, green, blue relative to green
WATER = np.array([0.04, 0.20, 0.19])            # colour of endless water
NOISE = 0.012                                   # camera noise, share of full brightness. ASSUMED


def fade(visibility_m):
    return 3.912 / visibility_m * FACTOR


def murk(rgb, distance, visibility_m, rng=None):
    """rgb: [h, w, 3] in 0..1, distance: [h, w] metres along the ray (inf = nothing there). Returns the image in 0..1 (float32)."""
    d = np.where(np.isfinite(distance), np.maximum(distance, 0.0), 1e3)[..., None]
    t = np.exp(-fade(visibility_m) * np.minimum(d, 1e3))
    out = rgb * t + WATER * (1 - t)
    if rng is not None:
        out = out + rng.normal(0, NOISE, out.shape)
    return np.clip(out, 0, 1).astype(np.float32)
