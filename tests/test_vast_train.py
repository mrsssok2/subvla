"""The full training run with a made-up Vast: money, the user's yes, deleting. Files and checkpoints: scripts/check_vast_local.py --train (real container)."""
import json
import sys
from types import SimpleNamespace

import pytest

from tests.test_vast_speed import world  # noqa: F401
from tests.test_vla_runs import script

T = script("vast_train")
CHEAP = {"id": 5, "dph_total": 0.42, "geolocation": "Poland, PL", "inet_up_cost": 0.002, "inet_down_cost": 0.002}


def test_nothing_is_rented_without_the_yes(world, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(T, "APPROVED", None)
    monkeypatch.setattr(sys, "argv", ["x", "run", "--out", str(world / "o"), "--upload", str(world), "--spent", str(world)])
    assert T.main() == 1 and "not agreed" in capsys.readouterr().out and not (world / "calls.txt").exists()
    monkeypatch.setattr(sys, "argv", ["x", "run", "--pretend"])
    monkeypatch.delenv("FAKE_DIR")
    assert T.main() == 1


@pytest.mark.parametrize("approved,ask", [(250, 251), (200, 250), (900, 300)])
def test_never_over_the_cap(world, monkeypatch, approved, ask):  # noqa: F811
    monkeypatch.setattr(T, "APPROVED", approved)
    monkeypatch.setattr(sys, "argv", ["x", "run", "--max-total-inr", str(ask), "--out", str(world / "o"), "--upload", str(world), "--spent", str(world)])
    assert T.main() == 1 and not (world / "calls.txt").exists()


def test_what_was_spent_before_counts(tmp_path):
    (tmp_path / "spent.json").write_text(json.dumps([{"box": 1, "inr": 20.5}, {"box": 2, "inr": 10}]))
    assert T.money(tmp_path) == 30.5
    a, b = (T.offer([CHEAP], 84, left)["hours"] for left in (250, 219.5))
    assert a > b and b * 0.42 * 84 <= 219.5 - T.SPARE_INR


def test_the_offer_counts_traffic_and_avoids_china():
    china, dear = CHEAP | {"id": 1, "dph_total": 0.1, "geolocation": "China, CN"}, CHEAP | {"id": 2, "dph_total": 0.38, "inet_up_cost": 0.04}
    assert T.offer([china, dear, CHEAP], 84, 220)["offer"] == 5
    with pytest.raises(T.V.Stop):
        T.offer([china], 84, 220)


def test_three_checkpoints_and_the_final_one_stay(tmp_path):
    for m, steps in (("camera_sonar", range(1, 8)), ("camera_only", range(1, 3))):
        for s in steps:
            (tmp_path / f"{m}_{s * 300:06d}.tar").touch()
    T.tidy(tmp_path, "camera_sonar", 2100)
    T.tidy(tmp_path, "camera_only", None)
    assert [f.stem[-4:] for f in sorted(tmp_path.glob("camera_sonar*"))] == ["1200", "1500", "1800", "2100"] and len(list(tmp_path.glob("camera_only*"))) == 2


def test_a_full_disk_means_no_box(world, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(T, "APPROVED", 250)
    monkeypatch.setattr(T.shutil, "disk_usage", lambda p: type("D", (), {"free": 19 * 1024**3}))
    monkeypatch.setattr(sys, "argv", ["x", "run", "--out", str(world / "o"), "--upload", str(world), "--spent", str(world)])
    assert T.main() == 1 and "20 GB" in capsys.readouterr().out and not (world / "calls.txt").exists()


def test_no_box_from_a_network_that_blocks_the_ports(world, monkeypatch, capsys):  # noqa: F811
    """Attempts 3 and 5: the university network refused every high port, the boxes were fine."""
    monkeypatch.setattr(T, "APPROVED", 250)
    monkeypatch.setattr(T, "disk_ok", lambda: True)
    monkeypatch.setattr(T.V, "network_ok", lambda: False)
    monkeypatch.setattr(sys, "argv", ["x", "run", "--out", str(world / "o"), "--upload", str(world), "--spent", str(world)])
    assert T.main() == 1 and "blocks high port" in capsys.readouterr().out and "create" not in (world / "calls.txt").read_text()


class Cloud:
    """Vast's API: running or not, a new sign of life or not, or no answer at all."""
    def __init__(self):
        self.t, self.on, self.alive, self.up, self.phase = 0.0, True, True, True, "training"

    def __call__(self, what, *a, **k):
        if not self.on:
            self.t += 90
            raise T.subprocess.TimeoutExpired("vastai", 90)
        if what == "show":
            return [{"id": 77, "actual_status": "running" if self.up else "exited"}]
        s = int(self.t) if self.alive else 0
        return f"SUBVLA {s // 3600 % 24:02d}:{s // 60 % 60:02d}:{s % 60:02d} RAM free MB 7, GPU 9\nSUBVLA STATE " + json.dumps({"phase": self.phase, "step": s, "why": "x"})


@pytest.fixture
def cloud(monkeypatch):
    c = Cloud()
    monkeypatch.setattr(T.V, "vast", c)
    monkeypatch.setattr(T, "disk_ok", lambda: True)
    monkeypatch.setattr(T, "time", SimpleNamespace(time=lambda: c.t))
    return c


def drop(c, w, seconds, left=99999):
    """So long without the direct connection, a look every 45 s."""
    end = c.t + seconds
    while c.t < end:
        c.t += 45
        w.look()
        if why := w.verdict(left):
            return why


def test_a_vpn_drop_never_deletes_a_training_box(cloud):
    w = T.Watch(77, 900)
    assert drop(cloud, w, 5 * 3600) is None and w.state["step"] > 10000                    # five hours, Vast's log shows life
    cloud.on = False
    assert drop(cloud, w, 3 * 3600) is None                                                # no internet at all: nothing can be known (SV-INC-2026-12-24-34)
    cloud.on, cloud.phase = True, "done"
    assert drop(cloud, w, 3600) is None                                                    # finished: the models wait for the VPN, up to the money cap


def test_what_does_delete_the_box(cloud):
    w = T.Watch(77, 900)
    assert "money" in drop(cloud, w, 100, left=30)
    cloud.alive = False
    t = cloud.t
    assert "no sign of life" in drop(cloud, w, 7200) and 850 < cloud.t - t < 1100          # Vast answers, but the box is silent: 15 minutes
    cloud.alive, cloud.phase, w = True, "stopped", T.Watch(77, 900)
    assert drop(cloud, w, 800) is None and "the box says" in drop(cloud, w, 400)            # 15 minutes for its last progress to come home
    cloud.phase, cloud.up, w = "training", False, T.Watch(77, 900)
    assert "gone" in drop(cloud, w, 900)


def test_a_slow_line_still_brings_checkpoints_home(tmp_path):
    """0.38 MB/s over the VPN: a checkpoint needs 9 minutes, a new one comes every 5."""
    assert T.which([300, 600, 900], {600}, 9000) == 600 and T.which([300, 600, 900], set(), 9000) == 900
    assert T.which([600, 900], {300}, 9000) == 900 and T.which([8700, 9000], {8700}, 9000) == 9000
    (tmp_path / "light").mkdir()

    class Slow:
        n = 0

        def ask(self, cmd):
            Slow.n += 1
            return "\n".join(f"camera_sonar_{s * 300:06d}.tar 90 x" for s in range(max(1, Slow.n - 5), Slow.n + 1))       # one new checkpoint per look

        def get(self, remote, dest, size, want, patience):
            part = dest.with_name(dest.name + ".part")
            part.write_bytes((part.read_bytes() if part.exists() else b"") + b"x" * 40)
            if part.stat().st_size < size:
                return False
            part.rename(dest)
            return True
    for _ in range(12):
        T.fetch(Slow(), tmp_path, 9000)
    assert len(list((tmp_path / "light").glob("*.tar"))) == 3 and T.local(tmp_path, "camera_sonar")[0] >= 3000


def test_the_port_check(monkeypatch):
    class Open:
        def close(self):
            pass

    def only(ports):
        def connect(where, timeout):
            if where[1] not in ports:
                raise ConnectionRefusedError
            return Open()
        return connect
    for ports, good in (((), False), ((40118,), False), ((25502, 40118), True)):
        monkeypatch.setattr(T.V.socket, "create_connection", only(ports))
        assert T.V.network_ok() == good


def test_steps_that_fit():
    assert T.choose(0.5, 6) == T.MOST and T.choose(5, 6) is None
    assert T.choose(1.2, 5.5) is None                # too slow: stop and report
    for s in (0.6, 0.9, 1.05):
        n = T.choose(s, 5.5)
        assert T.FEWEST <= n <= T.MOST and T.hours_for(n, s) <= 5.5
    assert T.save_every(300 / 0.9) == 300 and T.save_every(40) == 40
