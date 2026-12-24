"""The check of the demos before training. Demos from the toy simulator."""
import gzip
import json
import shutil
import subprocess
import sys

import pytest

from subvla_core.exam import ROOT
from tests.test_vla_runs import script

C = script("check_demos")


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    out = tmp_path_factory.mktemp("demos") / "d"
    for step in ("motion", "pictures"):
        r = subprocess.run([sys.executable, str(ROOT / "scripts/vla_record.py"), step, "--out", str(out), "--sim", "toy", "--workers", "3", "--per-skill", "1"], capture_output=True, text=True)
        assert (out / "summary.json").exists(), r.stderr[-800:]
    return out


def facts(d):
    lists = [(d / f"{k}.txt").read_text().split() for k in ("train", "val")]
    rows = [C.one(d / "demos" / n) for k in lists for n in k]
    return rows, *lists


def test_good_demos_pass_and_missing_ones_do_not(recorded):
    rows, train, val = facts(recorded)
    faults, _, f = C.judge(rows, train, val, {"close_valve": 1})
    assert not faults and f["demos"] == len(rows) and 0 <= f["sonar_empty"] < 0.6
    assert C.judge(rows, train, val, {"close_valve": 150})[0]
    assert "the lists and the folders do not match" in C.judge(rows[1:], train, val, {})[0]
    assert any("same world twice" in x for x in C.judge([*rows, rows[0]], train, val, {})[0])


def test_coming_down_from_far_above_is_not_a_dark_sonar():
    """find_leak_0181 (Gazebo): starts 7.7 m above the pipe, 62 % of all its sonar pictures are empty, rightly."""
    case = {"pipelines": [{"points": [[0, 0], [10, 0]], "depth_m": 10.0}]}
    assert not C.near_pipe(case, [5, 0, -2.3]) and not C.near_pipe(case, [5, 3, -9])
    assert C.near_pipe(case, [5, 0.2, -9])


@pytest.mark.parametrize("harm,why", [("nan", "not a number"), ("gap", "0.2 s apart"), ("fast", "over 0.5"), ("zip", "cannot be read"), ("dark", "empty close to a pipe")])
def test_every_kind_of_damage_is_found(recorded, tmp_path, monkeypatch, harm, why):
    d = tmp_path / "close_valve_9999"
    shutil.copytree(next((recorded / "demos").iterdir()), d)
    f = d / "demo.json.gz"
    demo = json.loads(gzip.decompress(f.read_bytes()))
    if harm == "nan":
        demo["frames"][3]["state"][0] = float("nan")
    elif harm == "gap":
        demo["frames"][-1]["t"] += 1
    elif harm == "fast":
        demo["frames"][2]["action"][0] = 0.9
    elif harm == "zip":
        (d / "pictures.zip").write_bytes((d / "pictures.zip").read_bytes()[:5000])
    else:
        old = C.read_pictures
        monkeypatch.setattr(C, "read_pictures", lambda z, i: {k: v * 0 if k == "sonar" else v for k, v in old(z, i).items()})
    f.write_bytes(gzip.compress(json.dumps(demo).encode()))
    assert any(why in x for x in C.one(d)["faults"]), C.one(d)
