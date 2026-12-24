"""The paid speed test with a made-up Vast. Most important: whatever happens, the box is deleted."""
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from subvla_core.exam import ROOT
from tests.test_vla_runs import script

V = script("vast_speed_test")
FAKE = '''#!{py}
import json, os, sys
d = os.environ["FAKE_DIR"]; assert "--args" not in sys.argv or "--raw" in sys.argv[:sys.argv.index("--args")]; a = [x for x in sys.argv[1:] if x != "--raw"]; f = d + "/boxes.json"; mode = os.environ.get("FAKE_MODE", "")
boxes = json.load(open(f)) if os.path.exists(f) else []
open(d + "/calls.txt", "a").write(" ".join(a[:3]) + "\\n")
if a[:2] == ["search", "offers"]:
    print(json.dumps([{{"id": 1, "dph_total": 0.9, "gpu_name": "RTX 4090"}}, {{"id": 2, "dph_total": 0.45, "storage_cost": 0.2, "inet_down_cost": 0.002, "gpu_name": "RTX 4090"}}]))
elif a[:2] == ["create", "instance"]:
    boxes.append({{"id": 77, "label": a[a.index("--label") + 1], "offer": a[2], "start": a[a.index("--args"):], "actual_status": "running", "public_ipaddr": "1.2.3.4", "ports": {{"22/tcp": [{{"HostPort": "4567"}}]}}, "ssh_host": "ssh1.vast.ai", "ssh_port": 1234}})
    json.dump(boxes, open(f, "w"))
    print("garbage" if mode == "bad_reply" else json.dumps({{"success": True, "new_contract": 77}}))
elif a[:2] == ["show", "instances"]:
    print(json.dumps(boxes))
elif a[:2] == ["show", "instance"]:
    print(json.dumps(boxes[-1]))
elif a[0] == "logs":
    print("what the box printed" + ('\\nSUBVLA SUMMARY {{"seconds_per_step": 0.7, "result": "PILOT OK"}}' if mode == "cut_finished" else ""))
elif a[:2] == ["destroy", "instance"]:
    n = d + "/tries"; k = int(open(n).read()) + 1 if os.path.exists(n) else 1; open(n, "w").write(str(k))
    if mode != "stubborn" and (mode != "slow_delete" or k >= 3):
        json.dump([b for b in boxes if str(b["id"]) != a[2]], open(f, "w"))
'''
SSH = '''#!{py}
import os, sys
mode = os.environ.get("FAKE_MODE", ""); open(os.environ["FAKE_DIR"] + "/calls.txt", "a").write("ssh " + sys.argv[-1][:9000] + "\\n")
if sys.argv[-1] == "true" and mode == "no_login": print("Permission denied (publickey).", file=sys.stderr); sys.exit(255)
if "urlopen" in sys.argv[-1] and mode == "no_hub": sys.exit(1)
if "job.exit 2>" in sys.argv[-1]:
    if mode in ("cut", "cut_finished"): sys.exit(255)
    print({{"job_fails": "1", "job_hangs": ""}}.get(mode, "0"))
'''
SCP = '''#!{py}
import json, os, sys
mode = os.environ.get("FAKE_MODE", "")
if "-r" in sys.argv: open(sys.argv[-1] + "/summary.json", "w").write(json.dumps({{"seconds_per_step": 0.9}}))
elif mode == "upload_fails": sys.exit(1)
'''


@pytest.fixture
def world(tmp_path, monkeypatch):
    b = tmp_path / "bin"
    b.mkdir()
    for name, text in (("vastai", FAKE), ("ssh", SSH), ("scp", SCP)):
        (b / name).write_text(text.format(py=sys.executable))
        (b / name).chmod(0o755)
    (tmp_path / "t.tar").write_bytes(b"x" * 1000)
    (tmp_path / "k.pub").write_text("ssh-ed25519 AAAA test")
    monkeypatch.setenv("PATH", f"{b}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_DIR", str(tmp_path))
    monkeypatch.setattr(V.time, "sleep", lambda s: None)
    return tmp_path


def clock(monkeypatch):
    t = [0.0]
    monkeypatch.setattr(V, "time", SimpleNamespace(time=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + 10)))      # not the clock of subprocess


def go(world, monkeypatch, mode="", inr="45"):
    monkeypatch.setenv("FAKE_MODE", mode)
    monkeypatch.setattr(sys, "argv", ["x", "run", "--max-inr", inr, "--tar", str(world / "t.tar"), "--sha256", "abc", "--key", str(world / "k.pub"), "--out", str(world / "out"), "--poll", "0"])
    code = V.main()
    f = world / "out/speed_test.json"
    boxes = json.loads((world / "boxes.json").read_text()) if (world / "boxes.json").exists() else []
    return code, json.loads(f.read_text()) if f.exists() else None, boxes


def test_good_run(world, monkeypatch):
    code, info, boxes = go(world, monkeypatch)
    assert code == 0 and boxes == [] and info["deleted"] and info["offer"] == 2 and info["result"] == "OK"
    assert info["test_inr"] <= 45 and info["full_run"]["rows"][0]["models"] == 1
    calls = (world / "calls.txt").read_text()
    assert "job.sh" in calls and "heldout" not in calls
    assert all("/opt/conda/bin" in c for c in calls.splitlines() if c.startswith("ssh") and "python3" in c)


@pytest.mark.parametrize("mode", ["job_fails", "upload_fails", "bad_reply", "slow_delete"])
def test_the_box_is_deleted_whatever_happens(world, monkeypatch, mode):
    code, info, boxes = go(world, monkeypatch, mode)
    assert boxes == [] and info["deleted"] and (code == 0) == (mode == "slow_delete")


def test_a_box_that_cannot_be_deleted_is_shouted_about(world, monkeypatch, capsys):
    code, info, _ = go(world, monkeypatch, "stubborn")
    assert code == 1 and not info["deleted"] and "MAY STILL BE RUNNING" in capsys.readouterr().out


def test_a_job_cut_off_by_the_time_limit_still_leaves_its_logs(world, monkeypatch):
    clock(monkeypatch)
    code, info, boxes = go(world, monkeypatch, "job_hangs")
    assert code == 1 and boxes == [] and info["exit_code"] == "time limit" and (world / "out/box_77/summary.json").exists()


@pytest.mark.parametrize("mode,good", [("cut", False), ("cut_finished", True)])
def test_a_broken_connection_does_not_lose_the_numbers(world, monkeypatch, mode, good):
    """Box 67786765: the connection broke in the middle, the job and everything it said were lost."""
    clock(monkeypatch)
    code, info, boxes = go(world, monkeypatch, mode)
    assert boxes == [] and info["deleted"] and info["lost_connections"] >= 1 and (code == 0) == good
    assert info.get("seconds_per_step") == (0.7 if good else None) and ("connection lost" in info["exit_code"])


def test_a_box_without_hugging_face_is_given_back_before_the_upload(world, monkeypatch):
    code, info, boxes = go(world, monkeypatch, "no_hub")
    calls = (world / "calls.txt").read_text()
    assert code == 1 and boxes == [] and "Hugging Face" in info["result"] and "vla_box.py" not in calls


def test_no_box_in_china_even_if_it_is_the_cheapest():
    far, near = {"id": 1, "dph_total": 0.2, "geolocation": "Henan, CN"}, {"id": 2, "dph_total": 0.4, "geolocation": "Poland, PL"}
    assert V.plan([far, near], 0.1, 84, 45)["offer"] == 2
    with pytest.raises(V.Stop):
        V.plan([far], 0.1, 84, 45)


def test_a_box_that_refuses_the_login_is_given_back_soon_and_says_why(world, monkeypatch):
    """Box 67773816 ran for 33 paid minutes without a login, and nothing was written down."""
    clock(monkeypatch)
    code, info, boxes = go(world, monkeypatch, "no_login")
    assert code == 1 and boxes == [] and "login" in info["result"] and "Permission denied" in info["login"][0] and 9 < info["minutes_rented"] < 11
    assert "what the box printed" in (world / "out/box_77.log").read_text()


def test_addresses():
    both = {"public_ipaddr": "1.2.3.4 ", "ports": {"22/tcp": [{"HostPort": "4567"}]}, "ssh_host": "ssh1.vast.ai", "ssh_port": 1234}
    assert V.addresses(both) == [("root@1.2.3.4", "4567"), ("root@ssh1.vast.ai", "1234")]
    assert V.addresses({"ports": {}, "public_ipaddr": None}) == [] and len(V.addresses(both | {"ports": None})) == 1


def test_all_attempts_together_stay_within_the_ok(world, monkeypatch):
    (world / "out").mkdir()
    (world / "out/spent.json").write_text(json.dumps([{"box": 1, "inr": 18.0}]))
    assert go(world, monkeypatch, inr="28")[0] == 1 and not (world / "calls.txt").exists()
    assert go(world, monkeypatch, inr="27")[2] == [] and V.paid(world / "out") > 18


def test_ctrl_c_deletes_too(world, monkeypatch):
    def stop(*a):
        raise KeyboardInterrupt
    monkeypatch.setattr(V, "login", stop)
    code, info, boxes = go(world, monkeypatch)
    assert code == 1 and boxes == [] and info["result"] == "STOPPED by the user"


@pytest.mark.parametrize("inr", ["46", "300", "0"])
def test_never_more_than_the_ok(world, monkeypatch, inr):
    code, info, boxes = go(world, monkeypatch, inr=inr)
    assert code == 1 and info is None and boxes == [] and not (world / "calls.txt").exists()


def test_only_our_boxes_are_touched(world, monkeypatch):
    (world / "boxes.json").write_text(json.dumps([{"id": 5, "label": "somebody else"}]))
    assert go(world, monkeypatch)[2] == [{"id": 5, "label": "somebody else"}]


def test_time_and_money():
    p = V.plan([{"id": 1, "dph_total": 0.5, "storage_cost": 0.2}], 0.3, 84, 45)
    assert p["minutes"] <= 60 and p["minutes"] / 60 * p["inr_h"] <= 45
    with pytest.raises(V.Stop):
        V.plan([{"id": 1, "dph_total": 1.2}], 0.3, 84, 45)
    r = V.report({"inr_h": 44, "seconds_per_step": 0.9, "setup_hours": 0.6, "once_inr": 5, "test_inr": 30})
    assert r["left_inr"] == 270 and [x["fits"] for x in r["rows"]] == [True, True, True, True, True, True, False, False]


def test_the_start_command_of_the_box():
    """The clock starts before anything that can fail; the login service is ours; only our key gets in."""
    c = V.start_command(50, "ssh-ed25519 AAAA test")
    text = subprocess.run(["bash", "-c", c.replace("| bash", "| cat")], capture_output=True, text=True).stdout
    assert len(c) < 4000 and subprocess.run(["bash", "-n", "-c", text]).returncode == 0
    assert text.index("sleep 3000") < text.index("destroy instance $CONTAINER_ID") < text.index("apt-get") < text.index("/usr/sbin/sshd -D")
    assert "echo 'ssh-ed25519 AAAA test' >> /root/.ssh/authorized_keys" in text and "PasswordAuthentication=no" in text and "set -x" not in text
