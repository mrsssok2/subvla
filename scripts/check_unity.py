#!/usr/bin/env python3
"""Checks the Unity part WITHOUT starting Unity. About 20 s, CPU.

1. Compiles the C# with the compiler that lies in Unity's folder (csc) against Unity's own libraries. Unity itself is not started.
2. Compiles the formulas of the shader (Water.cginc) with g++ in an existing container and compares them with Python.
Not checked here: Surface.shader as a whole, and any picture. That needs the first Unity run (scripts/run_unity.sh --self-test).
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core import unity_scene as U  # noqa: E402
from subvla_core import water  # noqa: E402
from subvla_core.gazebo_backend import IMAGE  # noqa: E402

SHIM = r"""
#include <cmath>
#include <cstdio>
#include <algorithm>
typedef unsigned int uint;
struct float3 { float x, y, z; float3(float a, float b, float c) : x(a), y(b), z(c) {} };
static float3 operator*(float3 a, float3 b) { return float3(a.x * b.x, a.y * b.y, a.z * b.z); }
static float3 operator+(float3 a, float3 b) { return float3(a.x + b.x, a.y + b.y, a.z + b.z); }
static float3 operator-(float3 a, float3 b) { return float3(a.x - b.x, a.y - b.y, a.z - b.z); }
static float min(float a, float b) { return std::fmin(a, b); }
static float max(float a, float b) { return std::fmax(a, b); }
static float lerp(float a, float b, float t) { return a + t * (b - a); }
static float abs(float a) { return std::fabs(a); }
#include "/w/Water.cginc"
int main() {
    char k; float v[11];
    while (scanf(" %c", &k) == 1) {
        for (float &q : v) if (scanf("%f", &q) != 1) return 2;
        if (k == 'm') { float3 c = sv_murk(float3(v[0], v[1], v[2]), v[3], v[4], float3(v[5], v[6], v[7]), float3(v[8], v[9], v[10])); printf("%.7g %.7g %.7g\n", c.x, c.y, c.z); }
        if (k == 'c') printf("%.7g\n", sv_caustic(v[0], v[1], v[2]));
        if (k == 'n') printf("%.7g\n", sv_noise(float3(v[0], v[1], v[2])));
        if (k == 's') printf("%.7g\n", sv_curve(v[0]));
        if (k == 'l') printf("%.7g\n", sv_light(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7]));
    }
}
"""


def shader():
    r, ask, want = np.random.default_rng(0), [], []
    for _ in range(300):
        rgb, d, vis = r.uniform(0, 1, 3), float(r.choice([0, r.uniform(0, 12), 5000])), float(r.uniform(0.3, 10))
        ask.append(("m", *rgb, d, vis, *water.FACTOR, *water.WATER))
        want.append(water.murk(rgb[None, None], np.array([[d]]), vis)[0, 0].tolist())
        c, n, li = r.uniform(-20, 20, 3), r.uniform(-30, 30, 3), r.uniform(-0.3, 1, 8)
        ask += [("c", *c), ("n", *n), ("l", *li), ("s", li[0])]
        want += [[float(U.caustic(*c))], [U.noise(*n)], [U.light(*li)], [float(U.curve(li[0]))]]
    text = "".join(" ".join([a[0], *(f"{x:.9g}" for x in (*a[1:], *[0] * (12 - len(a))))]) + "\n" for a in ask)
    build = "cat > /tmp/a.cpp <<'EOF'\n" + SHIM + "\nEOF\ng++ -O1 -Wall -Wno-unused-function -o /tmp/a /tmp/a.cpp && cat > /tmp/in <<'EOF'\n" + text + "EOF\n/tmp/a < /tmp/in"
    done = subprocess.run(["docker", "run", "-i", "--rm", "--network", "none", "--memory", "1g", "--label", "project=subvla", "-v", f"{ROOT / 'unity/Assets/Resources'}:/w:ro",
                           "--entrypoint", "bash", IMAGE, "-s"], input=build, capture_output=True, text=True, timeout=100)
    got = [[float(x) for x in line.split()] for line in done.stdout.splitlines()]
    if done.returncode or [len(g) for g in got] != [len(w) for w in want]:
        return False, f"does not compile or run: {done.stderr[-1500:]}"
    worst = {k: max(max(abs(x - y) for x, y in zip(g, w)) for g, w, a in zip(got, want, ask) if a[0] == k) for k in "mcnls"}
    names = {"m": "water", "c": "light net", "n": "dirt", "l": "brightness", "s": "colour curve"}
    return max(worst.values()) < 1e-3, "largest difference to Python: " + ", ".join(f"{names[k]} {v:.1e}" for k, v in worst.items()) + f" (n = {len(ask)}, limit 1e-3)"


def win(path):
    return subprocess.run(["wslpath", "-w", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def csharp():
    data = Path(yaml.safe_load((ROOT / "config/unity.yaml").read_text())["editor"]).parent / "Data"
    csc = next(data.glob("DotNetSdk/sdk/*/Roslyn/bincore/csc.dll"), None)
    if csc is None:
        return None, "Unity's compiler was not found"
    refs = [data / "NetStandard/ref/2.1.0/netstandard.dll", *sorted((data / "Managed/UnityEngine").glob("*.dll"))]
    out = ROOT / "results/unity_check"
    out.mkdir(parents=True, exist_ok=True)
    rsp = ["-nologo", "-target:library", "-nostdlib", "-langversion:9.0", "-warnaserror", "-nowarn:1701,1702", "-deterministic", f'-out:"{win(out / "check.dll")}"',
           *(f'-r:"{win(p)}"' for p in refs), *(f'"{win(p)}"' for p in sorted((ROOT / "unity/Assets").rglob("*.cs")))]
    (out / "check.rsp").write_text("\n".join(rsp))
    done = subprocess.run([str(data / "DotNetSdk/dotnet.exe"), win(csc), "@" + win(out / "check.rsp")], capture_output=True, text=True, timeout=110, cwd="/mnt/c")
    return done.returncode == 0, "compiles without warnings" if done.returncode == 0 else (done.stdout + done.stderr)[-3000:]


def main():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as pool:
        jobs = {"C# against Unity's libraries": pool.submit(csharp), "Shader formulas against Python": pool.submit(shader)}
        res = {k: f.result() for k, f in jobs.items()}
    for k, (ok, text) in res.items():
        print(f"{'ok ' if ok else 'NOT CHECKED' if ok is None else 'FAIL'} {k}: {text}")
    print(json.dumps({"ok": all(ok for ok, _ in res.values())}))
    return 0 if all(ok for ok, _ in res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
