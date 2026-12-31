"""Offline tests of the exam on a rented box: made-up cases, no rental, heldout/ is never read. .venv/bin/python -m pytest -q tools/exam_box"""
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "tools/vast_compare")]
import box_exam as B  # noqa: E402
from test_exam import project  # noqa: E402, F401

from subvla_core import exam  # noqa: E402


def test_the_freeze_holds_in_a_clone_like_on_the_box(project, tmp_path):  # noqa: F811
    frozen = exam.freeze(project, "yes, freeze it")
    git = lambda *a: subprocess.run(["git", "-C", str(project), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
    git("add", "-A")
    git("commit", "-qm", "freeze")
    git("bundle", "create", str(tmp_path / "repo.bundle"), "HEAD")
    box = tmp_path / "box"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "repo.bundle"), str(box)], check=True)
    if (project / "models").exists():
        shutil.copytree(project / "models", box / "models")
    with pytest.raises(exam.ExamStop, match="missing"):                         # the cases are not in the repository
        exam.check_freeze(box)
    shutil.copytree(project / "heldout_v2", box / "heldout_v2")
    assert exam.check_freeze(box)["id"] == frozen["id"]
    code = next(p for p in (box / "subvla_core").rglob("*") if p.is_file())
    code.write_text(code.read_text() + "\n# changed\n")
    with pytest.raises(exam.ExamStop):
        exam.check_freeze(box)


def test_the_log_shows_no_case_content(tmp_path, capsys):
    B.quiet(tmp_path / "episodes.jsonl", {"key": "vla/r1/x/both", "ok": False, "rules": ["hit"], "fails": [], "steps": 2, "skills": ["close_valve"], "closest": {"diver_m": 1}})
    out = capsys.readouterr().out
    assert "vla/r1/x/both" in out and "hit" in out and "close_valve" not in out and "closest" not in out


def test_spoken_orders_are_heard_by_the_backend(tmp_path, monkeypatch):
    talk = "import sys, json\nfor l in sys.stdin: print(json.dumps({'text': json.loads(l)['text'].upper(), 'audio_s': 1.0, 'stt_s': 0.5}), flush=True)"
    b = B.ExamBackend(tmp_path / "raw", "toy", listener=lambda: subprocess.Popen([sys.executable, "-c", talk], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
    given = []
    monkeypatch.setattr(B.BoxBackend, "run", lambda self, job, case, limit: given.append(dict(self.heard)) or {})
    b.run({}, {"input": "spoken", "instruction": "close valve 1"}, 1)
    b.run({}, {"input": "typed", "instruction": "x"}, 1)
    b.close()
    assert given[0]["close valve 1"]["text"] == "CLOSE VALVE 1"


def test_a_slow_machine_is_refused(tmp_path):
    for p95, fine in ((131, True), (190, False)):
        (tmp_path / "answer_time.json").write_text(json.dumps({"4_plans": {"p95_ms": p95}}))
        assert B.suitable(tmp_path) is fine


def test_vla_baseline_hybrid_and_money_stops_cleanly(tmp_path, monkeypatch):
    calls = []

    class Program:
        make_backend = None

        def main(self):
            calls.append(sys.argv[1:4])
            if sys.argv[1] == "report":
                return 0
            who = sys.argv[3]
            (tmp_path / f"exam/{who}").mkdir(parents=True, exist_ok=True)
            (tmp_path / f"exam/{who}/summary.json").write_text(json.dumps({"result": "FAIL", "episodes": {"k": 1, "n": 1}, "stopped": stop, "missing": 0}))
            return 1
    monkeypatch.setattr(sys, "argv", ["x"])
    a = type("A", (), {"out": tmp_path, "until": None})()
    stop = None
    assert B.take(a, Program()) == 0 and [c[-1] for c in calls[:3]] == ["vla", "baseline", "hybrid"] and calls[3] == ["report"]
    stop = "time limit reached"
    assert B.take(a, Program()) == 3
    a.until = 1
    assert B.take(a, Program()) == 3


@pytest.fixture
def laptop():
    c = sys.modules.get("compare") or importlib.import_module("compare")
    kept = {k: getattr(c, k) for k in ("APPROVED_USD", "LABEL", "OUT", "UP", "DISK", "MOST_H", "RESERVE_S", "IDLE_S", "GB_IN", "DELETE_AFTER", "job")}
    import exam_box
    yield exam_box
    for k, x in kept.items():
        setattr(c, k, x)
    exam_box.V.LABEL = kept["LABEL"]
    del sys.modules["exam_box"]


def test_nothing_is_rented_without_the_yes(laptop, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(laptop.V, "vast", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(laptop.C, "APPROVED_USD", None)
    monkeypatch.setattr(sys, "argv", ["exam_box.py", "exam", "--max-usd", "2"])
    assert laptop.main() == 1 and not calls and "not said yes" in capsys.readouterr().out


def test_the_job(laptop):
    text = laptop.job("exam")
    assert "git clone -q up/repo.bundle" in text and "setup_speech.sh" in text and "box_exam.py --until" in text and "box_run.py" not in text and "code.tar" not in text and "up/cases.tar" in text
    assert laptop.C.OUT == ROOT / "results/exam2_box" and laptop.C.LABEL == "subvla-exam2"          # nothing of the first exam is touched
    assert subprocess.run(["bash", "-n"], input=text, text=True).returncode == 0


def test_collect_never_loses_finished_episodes(laptop, monkeypatch, tmp_path):
    monkeypatch.setattr(laptop, "ROOT", tmp_path / "p")
    monkeypatch.setattr(laptop, "E", {"cases": tmp_path / "p/heldout_v2", "papers": tmp_path / "p/docs/exam2", "results": tmp_path / "p/results/exam2"})
    monkeypatch.setattr(laptop.C, "OUT", tmp_path / "o")
    src, dst = tmp_path / "o/box_5/exam/vla", tmp_path / "p/results/exam2/vla"
    for d in (src, dst, tmp_path / "p/docs/exam2"):
        d.mkdir(parents=True)
    (tmp_path / "o/now.json").write_text('{"box": 5}')
    (tmp_path / "o/box_5/ledger.jsonl").write_text("{}\n")
    (dst / "episodes.jsonl").write_text("a\nb\n")
    (src / "episodes.jsonl").write_text("a\n")
    with pytest.raises(laptop.V.Stop):
        laptop.collect()
    (src / "episodes.jsonl").write_text("a\nb\nc\n")
    laptop.collect()
    assert (dst / "episodes.jsonl").read_text() == "a\nb\nc\n" and (tmp_path / "p/docs/exam2/ledger.jsonl").exists()
