#!/usr/bin/env python3
"""answer_time.py MODEL TOKENIZER OUT.json: how long the model needs for 1 to 4 candidate plans, and how much of it is preparing the input. Information for the 200 ms limit, which does not move."""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.vla_server import Smol  # noqa: E402
from subvla_core.vla_io import SHAPES, STATE  # noqa: E402


def main(folder, tokenizer, out):
    m = Smol(folder, tokenizer, "cuda", "bf16")
    r = np.random.default_rng(0)
    img, state, spent = {n: r.integers(0, 255, s, np.uint8) for n, s in SHAPES.items()}, np.zeros(len(STATE), np.float32), []
    pre = m.pre

    def timed(x):
        t = time.perf_counter()
        y = pre(x)
        m.torch.cuda.synchronize()
        spent.append(1000 * (time.perf_counter() - t))
        return y
    m.pre = timed
    result = {"gpu": m.torch.cuda.get_device_name(), "calls": 50}
    for n in (4, 3, 2, 1):
        t = []
        for i in range(60):
            t0 = time.perf_counter()
            m.plans("close valve 3", state, img, n, 0)
            t.append(1000 * (time.perf_counter() - t0))
        t, p = sorted(t[10:]), sorted(spent[-50:])
        result[f"{n}_plans"] = {"median_ms": round(t[25], 1), "p95_ms": round(t[47], 1), "preparing_median_ms": round(p[25], 1)}
    Path(out).write_text(json.dumps(result, indent=1))
    print("SUBVLA ANSWER TIME", json.dumps(result), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
