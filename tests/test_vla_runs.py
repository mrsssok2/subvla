"""The scripts around the VLA: recording with resume, the rented box with its rupee limit, speech, containers. All with stand-ins."""
import gzip
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tarfile
from argparse import Namespace

import pytest

from subvla_core import gazebo_backend as B
from subvla_core.exam import ROOT
from subvla_core.speech import Speech, SpeechFault, check_files, container_args
from subvla_core.vla_pilot import load_config


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


X = script("vla_box")
LOG = "".join(f"step:{10 * i} smpl:1K loss:{2 / i:.3f} grdn:1.0 lr:1e-5 updt_s:{5.0 if i == 1 else 0.5} data_s:0.100\n" for i in range(1, 11))


# ---- recording
def test_recording_continues_and_reports(tmp_path):
    def go(*a):
        return subprocess.run([sys.executable, "scripts/vla_record.py", *a, "--out", str(tmp_path / "d"), "--sim", "toy", "--workers", "3", "--per-skill", "1"],
                              cwd=ROOT, capture_output=True, text=True)
    r = go("motion")
    assert r.returncode == 0, r.stdout + r.stderr
    s = json.loads((tmp_path / "d/summary.json").read_text())
    assert all(n >= 1 for n in s["usable"].values()) and s["sim_errors"] == {} and "DRY RUN" in (tmp_path / "d/SUMMARY.md").read_text()
    n = len((tmp_path / "d/tries.jsonl").read_text().splitlines())
    with open(tmp_path / "d/tries.jsonl", "a") as f:
        f.write('{"name": "half a li')                  # a crash in the middle of writing
    assert go("motion").returncode == 0 and len((tmp_path / "d/tries.jsonl").read_text().splitlines()) == n + 1
    d = json.loads(gzip.decompress(next((tmp_path / "d/demos").glob("*/demo.json.gz")).read_bytes()))
    assert d["frames"] and d["case"]["why"] == "demonstration"
    r = subprocess.run([sys.executable, "scripts/vla_record.py", "motion", "--out", str(tmp_path / "d"), "--sim", "local"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode and "another simulator" in r.stderr
    r = subprocess.run([sys.executable, "scripts/vla_record.py", "motion", "--out", str(tmp_path / "e"), "--sim", "gazebo"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode and "lock is not held" in r.stderr


# ---- the rented box
def test_pack_has_no_exam_files_and_refuses_toy_demos(tmp_path):
    d = tmp_path / "d"
    (d / "demos/a").mkdir(parents=True)
    for f, t in (("train.txt", "a\n"), ("val.txt", ""), ("simulator.txt", "toy"), ("SUMMARY.md", "x"), ("demos/a/demo.json.gz", "x"), ("demos/a/pictures.zip", "x")):
        (d / f).write_text(t)
    with pytest.raises(X.Stop, match="toy"):
        X.pack(d, tmp_path / "up")
    big = X.pack(d, tmp_path / "up", dry=True)
    with tarfile.open(big) as t:
        code = tarfile.open(fileobj=io.BytesIO(t.extractfile("code.tar").read())).getnames()
        assert set(t.getnames()) == {"MANIFEST.json", "code.tar", "demos.tar"}
    assert {n.split("/")[0] for n in code} == {"subvla_core", "scripts", "config"} and not any("heldout/" in n for n in code)


class FakeBox(X.Box):
    """Programs take pretend time and write what the real ones would."""
    now = 1000.0
    train_h, log, ends, gpu = 3.0, LOG, 0, True

    def __init__(self, here, **a):
        here.mkdir(exist_ok=True)
        self.did = []
        super().__init__(Namespace(**{"model": "camera_sonar", "inr_per_hour": 44.0, "max_inr": 400.0, "pilot": False, **a}), here, clock=lambda: FakeBox.now)

    def check(self):
        self.reader = "pyav"

    def gpu_works(self):
        return self.gpu

    def run(self, cmd, log, hours=None):
        if self.hours_left() <= 0:
            raise X.Stop("the rupee limit is reached")
        self.did.append(cmd)
        hours, cut = 0.05, False
        if "vla_to_lerobot" in cmd[1]:
            (self.runs / "dataset/meta").mkdir(parents=True, exist_ok=True)
            (self.runs / "dataset/meta/stats.json").write_text("{}")
            log.write_text("ok\n")
        elif "--job_name=probe" in cmd:
            log.write_text(self.log)
        else:
            hours, cut = min(self.train_h, self.hours_left()), self.train_h > self.hours_left()
            step = 5000 if cut else 20000
            p = self.runs / self.a.model / f"checkpoints/{step:06d}/pretrained_model"
            p.mkdir(parents=True, exist_ok=True)
            (p / "config.json").write_text("{}")
            last = self.runs / self.a.model / "checkpoints/last"
            last.unlink(missing_ok=True)
            last.symlink_to(p.parent.name)
            log.write_text(self.log)
        FakeBox.now += hours * 3600
        return self.ends, cut


@pytest.fixture
def box(tmp_path):
    with tarfile.open(tmp_path / "demos.tar", "w"):
        pass
    FakeBox.now = 1000.0
    return tmp_path / "subvla"


def test_the_whole_box_run_and_unpacking(box, tmp_path, capsys):
    b = FakeBox(box)
    assert b.go() == 0 and b.info["result"] == "OK" and b.info["trained_steps"] == 20000
    assert b.info["seconds_per_step"] == pytest.approx(0.6) and b.info["projected_hours"] == pytest.approx(3.5)       # loading (first line) does not count
    text = (box / "runs/SUMMARY.md").read_text()
    assert "DELETE THE BOX" in text and "OK" in text
    tar = box / "runs/results_camera_sonar.tar"
    with pytest.raises(X.Stop, match="sha256"):
        X.unpack(tar, "0" * 64, tmp_path / "models")
    X.unpack(tar, X.sha(tar), tmp_path / "models")
    assert (tmp_path / "models/camera_sonar/pretrained_model/config.json").exists()
    with pytest.raises(X.Stop, match="exists already"):
        X.unpack(tar, X.sha(tar), tmp_path / "models")


def test_the_pilot_trains_nothing_and_a_too_high_cost_is_refused(box):
    b = FakeBox(box, pilot=True)
    assert b.go() == 0 and "nothing trained" in b.info["result"] and not any("--job_name=camera_sonar" in c for c in b.did)
    b = FakeBox(box, max_inr=100.0)
    assert b.go() == 1 and "over the limit" in b.info["result"] and not b.did          # dataset and probe are kept from before
    b = FakeBox(box)
    assert b.go() == 0 and [c for c in b.did if "--job_name=camera_sonar" in c] and len(b.did) == 1


def test_the_rupee_limit_ends_training_and_the_result_is_still_packed(box):
    b = FakeBox(box, max_inr=200.0)
    b.train_h = 99
    assert b.go() == 1 and b.info["result"] == "PARTLY TRAINED: rupee limit" and b.info["trained_steps"] == 5000
    assert b.info["spent_inr_by_time"] <= 200 and (box / "runs/results_camera_sonar.tar").exists()
    b = FakeBox(box, max_inr=200.0)                     # started again: the money already spent still counts
    assert b.go() == 1 and "STOPPED" in b.info["result"]
    b = FakeBox(box, max_inr=600.0)                     # the user allows more: continues from the checkpoint
    assert b.go() == 0 and any("--resume=true" in c for c in b.did[-1])


@pytest.mark.parametrize("log,why", [(LOG.replace("loss:0.200", "loss:nan"), "not a number"), ("no numbers", "no speed")])
def test_bad_probe_runs_stop(box, log, why):
    b = FakeBox(box)
    b.log = log
    assert b.go() == 1 and why in b.info["result"] and not any("--job_name=camera_sonar" in c for c in b.did)


@pytest.mark.parametrize("gcc", [None, "/usr/bin/gcc"])
def test_a_box_without_a_compiler_gets_one_before_lerobot(box, monkeypatch, gcc):
    """evdev (LeRobot -> pynput -> evdev) has to be compiled; the PyTorch runtime image has no gcc."""
    b = FakeBox(box)
    (b.up / "MANIFEST.json").write_text("{}")
    monkeypatch.setattr(X.shutil, "which", lambda name: gcc if name == "gcc" else "/usr/bin/" + name)
    monkeypatch.setattr(X.shutil, "disk_usage", lambda p: Namespace(free=60e9))
    monkeypatch.setattr(X.subprocess, "run", lambda cmd, **k: Namespace(returncode=1, stdout="RTX 4090, 24564\n"))
    b.must = lambda cmd, log, what: b.did.append(" ".join(cmd))
    X.Box.check(b)
    assert ["gcc" in c for c in b.did] == ([False] if gcc else [True, False]) and "lerobot[smolvla]==" in b.did[-1]


def test_a_box_without_a_gpu_says_so(box, monkeypatch):
    b = FakeBox(box)
    (b.up / "MANIFEST.json").write_text("{}")
    monkeypatch.setattr(X.shutil, "which", lambda name: None)
    with pytest.raises(X.Stop, match="needs a GPU"):
        X.Box.check(b)


def test_nothing_runs_on_the_processor_of_a_paid_box(box):
    b = FakeBox(box)
    b.gpu = False
    assert b.go() == 1 and "finds no GPU" in b.info["result"] and not any("vla_train.py" in c[1] for c in b.did)
    assert FakeBox(box, pilot=True).hours_left() > FakeBox(box).hours_left()


def test_the_real_runner_ends_its_program_at_the_limit(box):
    b = FakeBox(box, max_inr=1000.0)
    code, cut = X.Box.run(b, [sys.executable, "-c", "import time; print('x', flush=True); time.sleep(60)"], box / "runs/x.log", hours=1 / 3600)
    assert cut and code != 0
    assert X.Box.run(b, [sys.executable, "-c", "raise SystemExit(3)"], box / "runs/x.log") == (3, False)


def test_camera_only_is_trained_without_sonar(box):
    b = FakeBox(box, model="camera_only")
    assert b.go() == 0 and all("--subvla.camera_only" in c for c in b.did if "vla_train.py" in c[1])
    r = subprocess.run([sys.executable, "scripts/vla_box.py", "box", "--model", "camera_only", "--inr-per-hour", "44", "--max-inr", "2000"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 2 and "300" in r.stdout


# ---- speech
ECHO = "import sys, json\nfor l in sys.stdin:\n d = json.loads(l)\n print(json.dumps({'error': 'Bad'} if 'bad' in d['text'] else {'text': d['text'].upper(), 'audio_s': 1.5, 'stt_s': 99}), flush=True)"
CFG = {"prompt": "p", "stt_max_s": 15.0, "files": {}}


def test_speech_worker_talk_and_its_failures(capfd):
    starts = []

    def start():
        starts.append(1)
        return subprocess.Popen([sys.executable, "-c", ECHO], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    s = Speech(CFG, start)
    assert s.hear("close valve 1") == {"text": "CLOSE VALVE 1", "audio_s": 1.5, "stt_s": 15.0}
    s.hear("close valve 1")
    with pytest.raises(SpeechFault, match="Bad"):
        s.hear("bad")
    s.proc.kill()
    s.proc.wait()
    assert s.hear("again")["text"] == "AGAIN" and len(starts) == 2
    s.close()
    assert "close valve" not in "".join(capfd.readouterr()).lower()                     # exam texts are never printed


def test_speech_files_are_checked(tmp_path):
    (tmp_path / "m").write_bytes(b"x")
    f = {"path": str(tmp_path / "m"), "sha256": hashlib.sha256(b"x").hexdigest()}
    check_files({"files": {"m": f}})
    for bad in ({**f, "sha256": "0"}, {**f, "path": "/none"}):
        with pytest.raises(SpeechFault):
            check_files({"files": {"m": bad}})


# ---- containers and the exam's path
def test_containers_have_no_network_and_cannot_see_the_exam():
    a = B.server_args("n", "/tmp/x", {"camera_sonar": "models/vla/a"}, load_config())
    assert a[a.index("--network") + 1] == "none" and "type=tmpfs,destination=/repo/heldout" in a and "camera_sonar=/repo/models/vla/a" in a
    a = container_args("n", __import__("yaml").safe_load((ROOT / "config/speech.yaml").read_text()))
    assert a[a.index("--network") + 1] == "none" and not any("heldout" in x or x.endswith("/subvla:/repo:ro") for x in a)
    assert all(x.endswith(":ro") for i, x in enumerate(a) if a[i - 1] == "-v")


def test_backend_gives_the_worker_only_what_was_heard(monkeypatch, tmp_path):
    sent = []

    def fake_run(cmd, **kw):
        if "exec" in cmd:
            sent.append(json.loads(kw["input"]))
            name = cmd[-1].split("/out/")[1]
            (b.out / name).write_text('{"record": {}}')
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(B.subprocess, "run", fake_run)

    class Ears:
        def hear(self, text):
            return {"text": "heard", "audio_s": 1, "stt_s": 1}

        def close(self):
            pass
    monkeypatch.setattr(B, "Speech", Ears)
    b = B.GazeboBackend()
    case = {"input": "spoken", "instruction": "secret"}
    try:
        monkeypatch.setenv("SUBVLA_FLAGS", "")
        b.run({"key": "k", "controller": "baseline", "suite": "mission_v1"}, case, 5)
        monkeypatch.setenv("SUBVLA_FLAGS", "spoken_input")
        b.run({"key": "k", "controller": "baseline", "suite": "mission_v1"}, case, 5)
    finally:
        b.close()
    assert "heard" not in sent[0] and sent[1]["heard"]["text"] == "heard"


def test_the_speed_test_tells_what_fits(box):
    b = FakeBox(box, max_inr=300.0, pilot=True)
    assert b.go() == 0
    one, two = b.info["steps_that_fit"].values()
    s, rest = b.info["seconds_per_step"], 300.0 - b.info["spent_inr_by_time"]
    for n, steps in ((1, one), (2, two)):
        cost = n * (steps * s * 1.05 / 3600 + X.PACK_H) * 44
        assert steps % 1000 == 0 and cost <= rest + 1 and cost + n * 1000 * s * 1.05 / 3600 * 44 > rest - 1
    assert 0 < two < one
    small = FakeBox(box, max_inr=300.0, steps=3000)
    small.go()                                          # the stand-in always "trains" 20000 steps, so only the command counts here
    assert "--steps=3000" in small.did[-1] and "--policy.scheduler_decay_steps=3000" in small.did[-1]
