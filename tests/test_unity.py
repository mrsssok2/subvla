"""Unity pictures without Unity: the job is drawn by a stand-in that follows Unity's rules (fake_unity.py) and compared with the offline simulator."""
import gzip
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

from subvla_core import fake_unity, unity_scene as U
from subvla_core.exam import ROOT
from subvla_core.recorder import make_pictures, read_pictures
from subvla_core.rov import arm_fk
from subvla_core.toy_sim import ToySim
from tests.test_vla_runs import script

R = script("unity_render")
DEMOS = dict(R.test_demos())
VALVE = DEMOS["test_close_valve_0"]


def compare(demo, job, i=0):
    sim = ToySim(demo["case"])
    sim.rng = None
    sim.show(demo["frames"][i])
    got = fake_unity.draw(job, i)
    return max(float(np.abs(got[n] - sim.image(n)).mean()) * 255 for n in R.EYES)


@pytest.mark.parametrize("name", DEMOS)
def test_same_picture_as_the_offline_camera(name):
    job = json.loads(json.dumps(U.job(DEMOS[name], name, plain=True, body=False), allow_nan=False))
    assert max(compare(DEMOS[name], job, i) for i in range(2)) < 0.5


def test_mistakes_are_seen():
    """The comparison must notice a mirrored world, a wrong valve angle and other water."""
    job = U.job(VALVE, "x", plain=True, body=False)
    good = compare(VALVE, job)
    water = {**job, "visibility": job["visibility"] * 1.5}
    turned = json.loads(json.dumps(VALVE))
    turned["frames"][0]["valves"] = {k: v + 0.5 for k, v in turned["frames"][0]["valves"].items()}
    eyes = json.loads(json.dumps(job))
    for k in range(2):
        eyes["frames"][0]["eyes"][9 * k] *= -1
    assert compare(VALVE, water) > 3 * good and compare(VALVE, eyes) > 3 * good
    assert compare(VALVE, U.job(turned, "x", plain=True, body=False)) > good


def test_robot_arm_is_where_the_arm_is():
    f = VALVE["frames"][0]
    boxes = U.robot(f)
    assert len(boxes) == 7
    joints = [np.array(f["pos"]) + np.array(f["R"]) @ [x, 0, z] for x, z in arm_fk(f["arm"])]
    unity = lambda p: np.array([p[2], -p[0], p[1]])                          # back to our axes
    for k, (size, _, p) in enumerate(boxes[1:3]):                             # upper arm, forearm: from joint to joint
        middle, along = unity(p[:3]), unity(p[3:6])
        ends = [middle - along * size[0] / 2, middle + along * size[0] / 2]
        assert min(np.linalg.norm(ends[1] - j) for j in joints) < 1e-3, k
    left, right = (unity(p[:3]) for *_, p in boxes[-2:])
    assert np.linalg.norm(left - right) == pytest.approx(2 * (f["jaw"] + 0.004), abs=1e-4)


def test_looks_differ_but_repeat():
    a, b, c = U.look(1), U.look(1), U.look(2)
    assert json.dumps(a, default=list) == json.dumps(b, default=list) and a["ambient"] != c["ambient"]
    for s in range(200):
        k = U.look(s)
        assert np.linalg.norm(k["sun"]) == pytest.approx(1) and k["sun"][2] > 0.8 and 0.12 <= k["ambient"] <= 0.35
    job = U.job(VALVE, "x")
    assert job["visibility"] == VALVE["case"]["visibility_m"] and job["water"] == U.nums(U.WATER)      # the water is never random
    picked = [U.use_unity(f"d{i}", 0.5) for i in range(2000)]
    assert 0.45 < np.mean(picked) < 0.55 and picked == [U.use_unity(f"d{i}", 0.5) for i in range(2000)]


def test_job_fits_the_csharp_reader():
    """Every name in the job is a field in Render.cs (JsonUtility drops others silently), and lengths are right."""
    code, job = (ROOT / "unity/Assets/Editor/Render.cs").read_text(), U.job(VALVE, "x")
    for part in (job, job["cameras"][0], job["still"][0], job["frames"][0]):
        for k in part:
            assert f" {k};" in code or f" {k}," in code, k
    assert f"const int Version = {U.VERSION};" in code
    assert all(len(f["eyes"]) == 18 and len(f["poses"]) == 9 * len(job["moving"]) for f in job["frames"])
    assert all(len(s["pose"]) == 9 for s in job["still"]) and {s["shape"] for s in job["still"] + job["moving"]} <= {"box", "cyl", "ball"}


def test_light_like_gazebo():
    """Measured in the first Gazebo run (R1 pictures, water taken out, surfaces that look up): our table's colour and what Gazebo showed."""
    up = U.GAZEBO["ambient"] + U.GAZEBO["diffuse"] * U.GAZEBO["sun"][2]
    for table, shown in ((0.08, 0.264), (0.22, 0.423), (0.24, 0.441), (0.30, 0.494), (0.32, 0.509), (0.75, 0.749), (0.92, 0.820)):
        assert float(U.curve(table * up)) == pytest.approx(shown, abs=0.012), table
    assert float(U.curve(0.92 * U.GAZEBO["ambient"])) == pytest.approx(0.49, abs=0.012)                # a side in the shade
    v = np.linspace(0, 1, 50)
    assert np.allclose(U.curve(U.uncurve(v)), v)
    ways = [U.look(s) for s in range(300)]                                    # Gazebo's light lies inside the random range
    for k in ("ambient", "diffuse"):
        assert min(w[k] for w in ways) < U.GAZEBO[k] < max(w[k] for w in ways)


def test_too_close_is_water():
    job = U.job(VALVE, "x", plain=True)
    eye, f = job["cameras"][0], job["frames"][0]["eyes"][:9]
    wall = lambda far: (U.thing("box", (0.1, 5, 5), (1, 1, 1)), [*(np.array(f[:3]) + np.array(f[3:6]) * (far + 0.05)), *f[3:]])
    near, clear = (fake_unity.picture(job, eye, f, [wall(d)])[96, 128] for d in (0.02, 0.04))
    assert np.allclose(near, job["water"], atol=0.01) and clear.min() > 0.9


# ---- the runner
def toy_folder(root, names=("a", "b")):
    (root / "simulator.txt").parent.mkdir(parents=True, exist_ok=True)
    (root / "simulator.txt").write_text("toy")
    for n in names:
        demo = {**VALVE, "frames": VALVE["frames"][:2]}
        d = root / "demos" / n
        d.mkdir(parents=True)
        (d / "demo.json.gz").write_bytes(gzip.compress(json.dumps(demo).encode()))
        (d / "pictures.zip").write_bytes(make_pictures(demo, ToySim(demo["case"])))


def run(*a):
    return subprocess.run([sys.executable, "scripts/unity_render.py", *map(str, a)], cwd=ROOT, capture_output=True, text=True)


def test_dry_run_continue_and_repair(tmp_path):
    toy_folder(tmp_path)
    r = run("--demos", tmp_path, "--sim", "fake")
    s = json.loads((tmp_path / "unity/summary.json").read_text())
    assert r.returncode == 0 and s["ok"] and s["ready"] == 2 and "DRY RUN" in r.stdout and (tmp_path / "unity/sheet.jpg").exists(), r.stdout + r.stderr
    b = tmp_path / "demos/b/pictures_unity.zip"
    old = (tmp_path / "demos/a/pictures_unity.zip").stat().st_mtime_ns
    b.write_bytes(b.read_bytes()[:500])                                     # damaged: only this one is made again
    assert run("--demos", tmp_path, "--sim", "fake").returncode == 0
    assert (tmp_path / "demos/a/pictures_unity.zip").stat().st_mtime_ns == old and R.made(tmp_path / "demos/b", R.code_id())
    gz = (tmp_path / "demos/a/pictures.zip").read_bytes()
    plain, unity = read_pictures(gz, 1), read_pictures(gz, 1, (tmp_path / "demos/a/pictures_unity.zip").read_bytes())
    assert (plain["sonar"] == unity["sonar"]).all() and (plain["front"] != unity["front"]).any()


def test_refusals_leave_a_summary(tmp_path, monkeypatch):
    toy_folder(tmp_path / "d", ("a",))
    r = run("--demos", tmp_path / "d")
    assert r.returncode and "lock is not held" in r.stderr
    with pytest.raises(R.Stop, match="Gazebo demos"):
        R.demos_run(tmp_path / "d", "unity", 1, R.CFG)
    (tmp_path / "d/simulator.txt").write_text("gazebo")
    monkeypatch.setattr(R, "code_id", lambda: "other")
    with pytest.raises(R.Stop, match="self-test"):
        R.demos_run(tmp_path / "d", "unity", 1, R.CFG)
    r = run("--demos", tmp_path / "d", "--sim", "fake")
    assert r.returncode and "NOT OK" in (tmp_path / "d/unity/SUMMARY.md").read_text()


def test_only_an_own_windows_folder_is_used(tmp_path):
    for bad in (None, "/mnt/c", str(tmp_path)):
        with pytest.raises(R.Stop):
            R.work_folder({**R.CFG, "work_dir": bad})


def test_bad_pictures_are_not_packed(tmp_path):
    from PIL import Image
    toy_folder(tmp_path, ("a",))
    out = tmp_path / "out"
    out.mkdir()
    for n, size in (("front", (256, 192)), ("hand", (192, 192))):
        Image.new("RGB", size).save(out / f"{n}_0000.jpg")
    with pytest.raises(ValueError, match="black"):
        R.collect(out, tmp_path / "demos/a", 1, "c", 9.0)
    assert not (tmp_path / "demos/a/pictures_unity.zip").exists()


def test_messages_from_unitys_log(tmp_path):
    log = tmp_path / "unity.log"
    assert "no log" in R.why_failed(log)[0]
    log.write_text("x\nSUBVLA jobs done 1\nAssets/Editor/Render.cs(1,1): error CS1002: ; expected\nbye\n")
    assert R.why_failed(log) == ["Assets/Editor/Render.cs(1,1): error CS1002: ; expected"]


def test_self_test_dry_run(tmp_path):
    r = run("--self-test", "--sim", "fake", "--out", tmp_path)
    s = json.loads((tmp_path / "summary.json").read_text())
    assert r.returncode == 0 and s["ok"] and s["pictures"] == 48 and s["worst_mean_of_255"] < 1.5, r.stdout + r.stderr


def test_packing_unity_pictures_needs_the_flag(tmp_path, monkeypatch):
    X = script("vla_box")
    toy_folder(tmp_path / "d", names := [f"d{i}" for i in range(4)])
    for f, t in (("train.txt", "\n".join(names)), ("val.txt", ""), ("SUMMARY.md", "x")):
        (tmp_path / "d" / f).write_text(t)
    with pytest.raises(X.Stop, match="flag"):
        X.pack(tmp_path / "d", tmp_path / "up", dry=True, unity=True)
    monkeypatch.setenv("SUBVLA_FLAGS", "unity_images")
    with pytest.raises(X.Stop, match="missing"):
        X.pack(tmp_path / "d", tmp_path / "up", dry=True, unity=True)
    for n in names:
        (tmp_path / "d/demos" / n / "pictures_unity.zip").write_bytes(b"x")
    import tarfile
    with tarfile.open(X.pack(tmp_path / "d", tmp_path / "up", dry=True, unity=True)) as t, tarfile.open(fileobj=io.BytesIO(t.extractfile("demos.tar").read())) as inner:
        listed = inner.extractfile("unity.txt").read().decode().split()
        assert listed == [n for n in names if U.use_unity(n, 0.5)] and {f"demos/{n}/pictures_unity.zip" for n in listed} == {n for n in inner.getnames() if "unity.zip" in n}


def test_close_surfaces_as_in_gazebo():
    """The front camera sits inside the hull and must see through it; a surface under Gazebo's near limit is plain water (SV-INC-2026-12-24-21).
    The real proof is the likeness check of scripts/unity_render.py --demos."""
    from subvla_core.sdf import camera
    near = float(re.search(r"<near>([\d.]+)</near>", camera("front")).group(1))
    shader = (ROOT / "unity/Assets/Resources/Surface.shader").read_text()
    assert "Cull Back" in shader and f"i.ahead < {near:g})" in shader
    assert float(re.search(r"nearClipPlane = ([\d.]+)f", (ROOT / "unity/Assets/Editor/Render.cs").read_text()).group(1)) < near / 2
