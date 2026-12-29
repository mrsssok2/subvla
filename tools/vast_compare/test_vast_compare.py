"""Offline tests of the rented-box scripts: toy simulator, stand-in model, no rental, no network. .venv/bin/python -m pytest -q tools/vast_compare"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]
import box_run  # noqa: E402
import compare  # noqa: E402

STAND_IN = f"""import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]
from pathlib import Path
from fake_vla import Follower
from subvla_core.vla_link import serve
class S:
    names = {{'camera_sonar', 'camera_only'}}
    def __init__(self): self.p = Follower()
    def plans(self, model, *a): return self.p.plans(*a)
at = sys.argv[sys.argv.index('--socket') + 1]
serve(at, S(), ready=lambda: Path(at).with_name('vla.ready').write_text('ok'))
"""


@pytest.fixture
def server(tmp_path):
    (tmp_path / "server.py").write_text(STAND_IN)
    return [sys.executable, str(tmp_path / "server.py")]


@pytest.fixture
def data(tmp_path):
    """The development suites under the names of the box, and a made-up understanding of the spoken orders."""
    import yaml
    d, heard = tmp_path / "suites", {}
    d.mkdir()
    for seed in ("seed1", "seed4251"):
        src = ROOT / "results/dev_suites" / seed
        if not src.exists():
            pytest.skip("development suites are only on the laptop")
        (d / seed).symlink_to(src)
        for f in src.glob("*.yaml"):
            heard |= {c["instruction"]: {"text": c["instruction"], "audio_s": 1.0, "stt_s": 0.5} for c in yaml.safe_load(f.read_text())["cases"] if c.get("input") == "spoken"}
    (d / "heard.json").write_text(json.dumps(heard))
    return d


def run(monkeypatch, *args):
    real = box_run.BoxBackend.run
    monkeypatch.setattr(box_run.BoxBackend, "run", lambda self, job, case, limit_s: real(self, job, case, limit_s and 4))          # the toy simulator is slow: 4 s per flight
    monkeypatch.setattr(sys, "argv", ["box_run.py", *map(str, args)])
    return box_run.main()


def test_smoke(monkeypatch, tmp_path, data, server, capsys):
    assert run(monkeypatch, "smoke", "--data", data, "--out", tmp_path / "out", "--sim", "toy", "--server", *server) == 0
    s = json.loads((tmp_path / "out/smoke_summary.json").read_text())
    assert s["cases"] == 4 and s["robot_software_crashed"] == 0 and s["hours_ESTIMATE"]["comparison"] > 0
    text = capsys.readouterr().out
    assert text.count("SUBVLA EP") == 4 and "SUBVLA SMOKE" in text


def test_compare_runs_the_three_parts_and_goes_on_after_a_stop(monkeypatch, tmp_path, data, server, capsys):
    real = box_run.exam.all_jobs
    monkeypatch.setattr(box_run.exam, "all_jobs", lambda *a: [x for x in real(*a) if x[1]["id"].endswith("_01")])          # one case per suite
    args = ("compare", "--data", data, "--out", tmp_path / "out", "--sim", "toy", "--server", *server)
    assert run(monkeypatch, *args) == 0
    rows = {p.parent.parent.name: p.read_text().splitlines() for p in (tmp_path / "out").glob("*/*/episodes.jsonl")}
    assert {k: len(v) for k, v in rows.items()} == {"before": 5, "after": 5, "baseline": 2}
    assert {Path(p).parent.name for p in map(str, (tmp_path / "out/before").glob("*/identity.json"))} != {Path(p).parent.name for p in map(str, (tmp_path / "out/after").glob("*/identity.json"))}
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["box_run.py", *map(str, args)])
    assert box_run.main() == 0
    assert "SUBVLA EP" not in capsys.readouterr().out                           # nothing twice


def test_nothing_is_rented_without_the_yes(monkeypatch):
    calls = []
    monkeypatch.setattr(compare.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(compare, "APPROVED_USD", None)
    monkeypatch.setattr(sys, "argv", ["compare.py", "smoke", "--max-usd", "0.5"])
    assert compare.main() == 1 and not calls


def test_the_limit_counts_what_is_spent(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(compare, "OUT", tmp_path)
    monkeypatch.setattr(compare.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(compare, "APPROVED_USD", 3.0)
    compare.note(1, "smoke", 0.8)
    monkeypatch.setattr(sys, "argv", ["compare.py", "compare", "--max-usd", "2.5"])
    assert compare.main() == 1 and not calls


def test_choose():
    o = {"id": 1, "dph_total": 0.4, "geolocation": "Oklahoma, US", "inet_down_cost": 0.005, "inet_up_cost": 0.005}
    p = compare.choose([o, {**o, "id": 2, "dph_total": 0.1, "geolocation": "X, CN"}, {**o, "id": 3, "dph_total": 0.39, "inet_down_cost": 0.05}], 2.5, 6)
    assert p["offer"] == 1 and p["hours"] * 0.4 + p["traffic_usd"] <= 2.5
    with pytest.raises(compare.V.Stop):
        compare.choose([o], 0.2, 6)


def test_scripts_for_the_box_are_valid_and_hold_no_key():
    import base64
    start = base64.b64decode(compare.start_command(2, "ssh-ed25519 AAAA test").split()[1]).decode()
    for text in (start, compare.job("compare"), (HERE / "box_setup.sh").read_text()):
        assert subprocess.run(["bash", "-n"], input=text, text=True).returncode == 0
    assert "--api-key $CONTAINER_API_KEY" in start and "vast_api_key" not in start


def test_scores_come_out_of_the_log(monkeypatch, tmp_path):
    monkeypatch.setattr(compare, "OUT", tmp_path)
    monkeypatch.setattr(compare.V, "vast", lambda *a, **k: 'x\nSUBVLA EP after {"key": "a", "ok": true}\nSUBVLA EP after {"key": "a", "ok": true}\nSUBVLA EP after {"key": "b"\nSUBVLA JOB ENDED 0\n')
    assert compare.from_logs(7) == (1, True)


def test_box_is_kept_until_everything_is_home(monkeypatch, tmp_path):
    gone = []
    monkeypatch.setattr(compare, "OUT", tmp_path)
    monkeypatch.setattr(compare.V, "vast", lambda *a, **k: "log")
    monkeypatch.setattr(compare.V, "delete", lambda i: gone.append(i) or True)
    info = {"what": "compare", "began": 0, "usd_h": 0, "traffic_usd": 0, "job_exit": 0}
    box = compare.Box(type("A", (), {"key": Path("k.pub")}), 7, "root@x", "22")
    assert compare.finish(box, info, False) == 1 and not gone
    assert compare.finish(box, info, True) == 0 and gone == [7]


def test_an_incomplete_comparison_keeps_the_box(monkeypatch, tmp_path):
    gone = []
    monkeypatch.setattr(compare, "OUT", tmp_path)
    monkeypatch.setattr(compare.V, "vast", lambda *a, **k: "log")
    monkeypatch.setattr(compare.V, "delete", lambda i: gone.append(i) or True)
    box = compare.Box(type("A", (), {"key": Path("k.pub")}), 7, "root@x", "22")
    assert compare.finish(box, {"what": "compare", "began": 0, "usd_h": 0, "traffic_usd": 0, "job_exit": 1}, True) == 1 and not gone


@pytest.mark.parametrize("stop_works", [True, False])
def test_the_box_ends_itself(tmp_path, stop_works):
    """The clock of the start program, run for real with short times and a stand-in for vastai: stop first, delete if stopping does nothing."""
    import base64
    text = base64.b64decode(compare.start_command(0, "k").split()[1]).decode()
    a, b = text.index("(\n  while true"), text.index(") &\n", text.index("(\n  while true"))
    clock = text[a:b + 1].replace("/workspace", str(tmp_path)).replace("/opt/va/bin/vastai", str(tmp_path / "vastai")).replace("sleep 20", "sleep 0.05").replace("sleep 60", "sleep 0.05")
    (tmp_path / "end").write_text("1")
    (tmp_path / "vastai").write_text(f'#!/bin/bash\necho "$1" >> {tmp_path}/calls\n' + ("kill $PPID\n" if stop_works else '[ "$1" = destroy ] && touch ' + f"{tmp_path}/deleted\n"))
    (tmp_path / "vastai").chmod(0o755)
    try:
        subprocess.run(["bash", "-c", clock], timeout=4, capture_output=True, env={"PATH": "/usr/bin:/bin", "CONTAINER_ID": "7", "CONTAINER_API_KEY": "x"})
    except subprocess.TimeoutExpired:
        pass
    calls = (tmp_path / "calls").read_text().split()
    assert calls[0] == "stop" and (stop_works or (calls[:9] == ["stop"] * 8 + ["destroy"] and (tmp_path / "deleted").exists()))


def test_the_comparison_stops_cleanly_when_the_money_is_used_up(monkeypatch, tmp_path, data, server):
    import time
    real = box_run.exam.all_jobs
    monkeypatch.setattr(box_run.exam, "all_jobs", lambda *a: [x for x in real(*a) if x[1]["id"].endswith("_01")])
    assert run(monkeypatch, "compare", "--data", data, "--out", tmp_path / "out", "--sim", "toy", "--until", time.time() + 5, "--server", *server) == 3
    n = sum(len(p.read_text().splitlines()) for p in (tmp_path / "out").glob("*/*/episodes.jsonl"))
    assert 1 <= n < 12


@pytest.mark.parametrize("code, kept", [(0, False), (3, False), (1, True), (None, True)])
def test_when_the_box_is_deleted(monkeypatch, tmp_path, code, kept):
    gone = []
    monkeypatch.setattr(compare, "OUT", tmp_path)
    monkeypatch.setattr(compare.V, "vast", lambda *a, **k: "log")
    monkeypatch.setattr(compare.V, "delete", lambda i: gone.append(i) or True)
    box = compare.Box(type("A", (), {"key": Path("k.pub")}), 7, "root@x", "22")
    compare.finish(box, {"what": "compare", "began": 0, "usd_h": 0, "traffic_usd": 0, "job_exit": code}, True)
    assert gone == ([] if kept else [7])


def test_a_case_that_cannot_be_graded_does_not_stop_the_other_parts(monkeypatch, tmp_path, data, server):
    real, run_one = box_run.exam.all_jobs, box_run.BoxBackend.run
    monkeypatch.setattr(box_run.exam, "all_jobs", lambda *a: [x for x in real(*a) if x[1]["id"].endswith("_01") and x[0]["suite"] != "safety_v1"])

    def broken(self, job, case, limit_s):
        if job["controller"] == "vla" and job["suite"] == "mission_v1":
            raise box_run.GazeboFault("NoRecord")
        return run_one(self, job, case, limit_s)
    monkeypatch.setattr(box_run.BoxBackend, "run", broken)
    assert run(monkeypatch, "compare", "--data", data, "--out", tmp_path / "out", "--sim", "toy", "--server", *server) == 1
    assert {p.parent.parent.name for p in (tmp_path / "out").glob("*/*/episodes.jsonl")} == {"before", "after", "baseline"}
