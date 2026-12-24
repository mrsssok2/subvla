#!/usr/bin/env python3
"""Camera pictures from Unity for the recorded demos. Start it with scripts/run_unity.sh, which takes the machine lock.

  run_unity.sh --self-test              first: a few plain pictures against the offline ray-caster (geometry, axes, water, colours)
  run_unity.sh --demos DIR [--hours H]  DIR/demos/*/pictures_unity.zip for every demo that has Gazebo pictures; the same command continues
  --sim fake                            dry run without Unity
Always leaves SUMMARY.md and summary.json (in DIR/unity/ or results/unity_self_test/). Settings: config/unity.yaml. Details: docs/unity.md
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from subvla_core import cameras, demo_cases, fake_unity, unity_scene  # noqa: E402
from subvla_core.heldout_check import at  # noqa: E402
from subvla_core.recorder import read_pictures  # noqa: E402
from subvla_core.rov import ARM_FOLDED, JAW_OPEN, rot  # noqa: E402
from subvla_core.toy_sim import ToySim  # noqa: E402

CFG = yaml.safe_load((ROOT / "config/unity.yaml").read_text())
MARK = "subvla_unity_work.txt"          # only a folder with this file, or an empty one, is used on the Windows disk
EYES = ("front", "hand")
CODES = {0: "finished", 1: "some jobs failed", 2: "bad arguments", 3: "the shader does not work", 4: "time limit", 99: "ended by the time limit from outside"}


class Stop(Exception):
    """A clear reason to stop."""


def code_id():
    """Changes when anything changes that can change a picture."""
    h = hashlib.sha256()
    for f in sorted([*(ROOT / "unity").rglob("*"), *(ROOT / f"subvla_core/{n}.py" for n in ("unity_scene", "layout", "cameras", "rov", "sdf", "water"))]):
        if f.is_file():
            h.update(str(f.relative_to(ROOT)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:12]


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---- Unity
def win(path):
    return subprocess.run(["wslpath", "-w", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def launch(exe, args, minutes):
    """Starts a Windows program without a window and waits. Ends exactly this one when the time is over (code 99)."""
    q = lambda s: "'" + s.replace("'", "''") + "'"
    line = " ".join(f'"{a}"' if " " in a or "\\" in a else a for a in args)
    ps = (f"$p = Start-Process -FilePath {q(exe)} -ArgumentList {q(line)} -WindowStyle Hidden -PassThru; $null = $p.Handle; "
          f"if (-not $p.WaitForExit({int(minutes * 60000)})) {{ Stop-Process -Id $p.Id -Force; exit 99 }}; exit $p.ExitCode")
    return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], stdin=subprocess.DEVNULL, capture_output=True, cwd="/mnt/c").returncode


def work_folder(cfg):
    if not cfg["work_dir"]:
        raise Stop("config/unity.yaml, work_dir: a folder on the Windows disk is needed, and only the user may choose it")
    w = Path(cfg["work_dir"])
    if not str(w).startswith("/mnt/") or len(w.parts) < 4:
        raise Stop("work_dir must be a folder of its own on a Windows disk, like /mnt/c/subvla_unity")
    if w.exists() and any(w.iterdir()) and not (w / MARK).exists():
        raise Stop("work_dir is not empty and not ours: nothing touched")
    if not Path(cfg["editor"]).exists():
        raise Stop("Unity was not found at the path in config/unity.yaml")
    w.mkdir(parents=True, exist_ok=True)
    (w / MARK).write_text("Working folder of ~/projects/subvla (scripts/unity_render.py). Can be deleted when no run is active.\n")
    if shutil.disk_usage(w).free < cfg["min_free_gb"] * 1e9:
        raise Stop("not enough space on the Windows disk")
    return w


def why_failed(log):
    lines = log.read_text(errors="replace").splitlines() if log.exists() else ["Unity wrote no log: did it start?"]
    hits = [x.strip()[:300] for x in lines if any(k in x for k in ("SUBVLA ", "error CS", "Shader error", "No valid Unity", "Multiple Unity instances", "Out of memory"))
            and "jobs done" not in x]
    return hits[:6] or [x.strip()[:300] for x in lines[-3:]]


def draw(jobs, work, sim, minutes, cfg):
    """jobs: iterator of (name, job). Writes them, starts the renderer once. Returns (folder with pictures, exit code, messages)."""
    j, out = work / "jobs", work / f"out_{code_id()}"
    shutil.rmtree(j, ignore_errors=True)
    j.mkdir(parents=True)
    out.mkdir(exist_ok=True)
    (out / "STOP").unlink(missing_ok=True)
    for name, job in jobs:
        (j / f"{name}.json").write_text(json.dumps(job, separators=(",", ":"), allow_nan=False))
    if sim == "fake":
        return out, fake_unity.run(j, out), []
    project, log = work / "project", work / "unity.log"
    for part in ("Assets", "Packages", "ProjectSettings"):      # Unity's own Library folder stays, so the next start is quicker
        shutil.rmtree(project / part, ignore_errors=True)
        shutil.copytree(ROOT / "unity" / part, project / part)
    log.unlink(missing_ok=True)
    args = ["-batchmode", "-projectPath", win(project), "-executeMethod", "SubVla.Render.Run", "-logFile", win(work) + "\\unity.log", "-svJobs", win(j), "-svOut", win(out),
            "-svMinutes", f"{minutes:.1f}"]
    try:
        code = launch(win(cfg["editor"]), args, minutes + 20)
    except KeyboardInterrupt:
        (out / "STOP").write_text("")                           # Unity ends by itself after the current demo
        raise
    return out, code, why_failed(log) if code not in (0, 4) else []


def read(path):
    return np.asarray(Image.open(path).convert("RGB"))


# ---- self-test
def test_demos():
    """Standing robots around a valve, a flange and a pipe, tilted, arm in and out. No flight needed."""
    r = np.random.default_rng(5)
    for skill in demo_cases.SKILLS:
        for seed in (0, 1):
            case = demo_cases.case(skill, seed, 0.0)
            pipe, part = next(((p, q) for p in case["pipelines"] for q in p["parts"]), (case["pipelines"][0], None))
            x, y = at(pipe["points"], part["along_m"] if part else 1.0)
            frames = []
            for i in range(4):
                a, far = r.uniform(0, 2 * np.pi), r.uniform(0.7, 1.8)
                yaw = a + np.pi + r.uniform(-0.3, 0.3)
                frames.append({"t": 2.0 * i, "pos": [x + far * np.cos(a), y + far * np.sin(a), -pipe["depth_m"] + r.uniform(0.5, 1.1)],
                               "R": rot(*r.uniform(-0.15, 0.15, 2), yaw).tolist(), "arm": list(ARM_FOLDED if i % 2 else (-20.0, 50.0, -60.0)), "wrist": 30.0 * i, "jaw": JAW_OPEN / 2,
                               "valves": {q["name"]: float(r.uniform(0, 1)) for p in case["pipelines"] for q in p["parts"] if q["type"] == "valve"}})
            yield f"test_{skill}_{seed}", {"case": case, "seed": seed, "frames": frames}


def difference(folder, demo):
    sim, rows = ToySim(demo["case"]), []
    sim.rng = None
    for i, f in enumerate(demo["frames"]):
        sim.show(f)
        for name in EYES:
            d = np.abs(read(folder / f"{name}_{i:04d}.jpg").astype(float) - sim.image(name) * 255)
            rows.append((float(d.mean()), float((d > 12).mean())))
    return rows


def self_test(sim, cfg, out):
    demos = dict(test_demos())
    work = out / "work" if sim == "fake" else work_folder(cfg)
    folder, code, notes = draw(((n, unity_scene.job(d, n, plain=True, body=False)) for n, d in demos.items()), work, sim, 20, cfg)
    if code:
        raise Stop(f"{CODES.get(code, f'exit code {code}')}: {' | '.join(notes)}")
    rows = [r for n, d in demos.items() for r in difference(folder / n, d)]
    mean, share = max(r[0] for r in rows), max(r[1] for r in rows)
    ok = mean <= cfg["self_test"]["max_mean"] and share <= cfg["self_test"]["max_far"]
    keep = out / "pictures"
    shutil.rmtree(keep, ignore_errors=True)
    shutil.copytree(folder, keep)
    shutil.rmtree(folder)
    return {"ok": ok, "pictures": len(rows), "worst_mean_of_255": round(mean, 2), "worst_share_far_off": round(share, 4), "limits": cfg["self_test"]}


# ---- demos
def like(a, b):
    """Correlation of the brightness of two pictures: 1 = same scene, 0 = nothing in common."""
    a, b = (x.astype(float).mean(2).ravel() for x in (a, b))
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 1 and b.std() > 1 else None


def collect(folder, demo_dir, frames, code, visibility):
    """Checks the pictures of one demo and packs them. Returns the likeness to Gazebo's front pictures (clear water only)."""
    b, gz, seen = io.BytesIO(), (demo_dir / "pictures.zip").read_bytes(), []
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        z.writestr("unity.json", json.dumps({"code": code, "frames": frames}))
        for i in range(frames):
            for name in EYES:
                img, c = read(folder / f"{name}_{i:04d}.jpg"), cameras.CAMERAS[name]
                if img.shape != (c["height"], c["width"], 3) or img.mean() < 2:
                    raise ValueError("wrong size or black")
                z.write(folder / f"{name}_{i:04d}.jpg", f"{name}_{i:04d}.jpg")
                if name == "front" and visibility >= 4 and i % 15 == 0:
                    seen.append(like(img, read_pictures(gz, i)["front"]))
    save(demo_dir / "pictures_unity.zip", b.getvalue())
    shutil.rmtree(folder)
    seen = [s for s in seen if s is not None]
    return statistics.median(seen) if seen else None


def made(demo_dir, code):
    try:
        with zipfile.ZipFile(demo_dir / "pictures_unity.zip") as z:
            return json.loads(z.read("unity.json"))["code"] == code
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return False


def sheet(dirs, path):
    """For the user to look at: Gazebo front, Unity front, Gazebo hand, Unity hand, one demo per row."""
    rows = []
    for d in dirs:
        n = len(json.loads(gzip.decompress((d / "demo.json.gz").read_bytes()))["frames"]) // 2
        gz = read_pictures((d / "pictures.zip").read_bytes(), n)
        with zipfile.ZipFile(d / "pictures_unity.zip") as z:
            un = {k: read(io.BytesIO(z.read(f"{k}_{n:04d}.jpg"))) for k in EYES}
        rows.append(np.concatenate([gz["front"], un["front"], gz["hand"], un["hand"]], 1))
    Image.fromarray(np.concatenate(rows)).save(path, quality=90)


def demos_run(root, sim, hours, cfg):
    kind = (root / "simulator.txt").read_text() if (root / "simulator.txt").exists() else None
    if kind != ("toy" if sim == "fake" else "gazebo"):
        raise Stop(f"these demos come from: {kind}. Unity is for Gazebo demos, the dry run for toy demos")
    code = code_id()
    if sim == "unity":
        test = ROOT / "results/unity_self_test/summary.json"
        t = json.loads(test.read_text()) if test.exists() else {}
        if not (t.get("ok") and t.get("code") == code and t.get("sim") == "unity"):
            raise Stop("first the self-test: scripts/run_unity.sh --self-test")
    dirs = [d for d in sorted((root / "demos").iterdir()) if (d / "pictures.zip").exists()]
    todo = {d.name: d for d in dirs if not made(d, code)}
    size = {}

    def jobs():
        for name, d in todo.items():
            demo = json.loads(gzip.decompress((d / "demo.json.gz").read_bytes()))
            size[name] = (len(demo["frames"]), demo["case"]["visibility_m"])
            yield name, unity_scene.job(demo, name, body=sim == "unity")      # the toy camera of the dry run shows no arm
    result, errors, looks = "nothing to do", Counter(), []
    notes, folder = [], None
    if todo:
        folder, exit_code, notes = draw(jobs(), root / "unity/work" if sim == "fake" else work_folder(cfg), sim, hours * 60, cfg)
        result = CODES.get(exit_code, f"exit code {exit_code}")
    for name, d in todo.items():
        if (folder / name / "DONE").exists():
            try:
                looks.append(collect(folder / name, d, size[name][0], code, size[name][1]))
            except (OSError, ValueError) as e:
                errors[type(e).__name__] += 1
                shutil.rmtree(folder / name)                # made anew next time
    ready = [d for d in dirs if made(d, code)]
    if ready:
        (root / "unity").mkdir(exist_ok=True)
        sheet(ready[:: max(1, len(ready) // 6)][:6], root / "unity/sheet.jpg")
    looks = [x for x in looks if x is not None]
    match = round(statistics.median(looks), 3) if looks else None
    return {"ok": bool(dirs) and len(ready) == len(dirs) and (match is None or match >= cfg["min_match"]), "renderer": result, "demos": len(dirs), "ready": len(ready),
            "bad": dict(errors), "match_with_gazebo": match, "match_n": len(looks), "match_limit": cfg["min_match"], "messages": notes}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--self-test", action="store_true")
    g.add_argument("--demos", type=Path)
    p.add_argument("--sim", choices=["unity", "fake"], default="unity")
    p.add_argument("--hours", type=float, default=6.0)
    p.add_argument("--out", type=Path, help="folder for the self-test's result")
    a = p.parse_args()
    owner = os.environ.get("GPU_LOCK_OWNER_PID", "")
    if a.sim == "unity" and not (owner.isdigit() and Path(f"/proc/{owner}").exists()):
        sys.exit("the machine lock is not held: scripts/run_unity.sh ...")
    if a.self_test:
        out = a.out or ROOT / ("results/unity_self_test" if a.sim == "unity" else "results/unity_self_test_fake")
    else:
        out = a.demos / "unity"
    out.mkdir(parents=True, exist_ok=True)
    s, t0 = {"ok": False, "stopped": "unexpected end"}, time.monotonic()
    try:
        s = self_test(a.sim, CFG, out) if a.self_test else demos_run(a.demos, a.sim, a.hours, CFG)
    except Stop as e:
        s = {"ok": False, "stopped": str(e)}
    except KeyboardInterrupt:
        s = {"ok": False, "stopped": "stopped by the user"}
    except Exception as e:
        s = {"ok": False, "stopped": type(e).__name__}
        raise
    finally:
        s = {"what": "self-test" if a.self_test else "demos", "sim": a.sim, "code": code_id(), **s, "minutes": round((time.monotonic() - t0) / 60, 1)}
        save(out / "summary.json", json.dumps(s, indent=1).encode())
        save(out / "SUMMARY.md", (f"# Unity {s['what']}: {'OK' if s['ok'] else 'NOT OK'}{'' if a.sim == 'unity' else ' (DRY RUN without Unity)'}\n\n"
                                  + "".join(f"- {k}: {v}\n" for k, v in s.items())).encode())
        print((out / "SUMMARY.md").read_text())
    return 0 if s["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
