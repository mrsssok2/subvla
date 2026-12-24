"""The full training run with a made-up Vast: money, the user's yes, deleting. Files and checkpoints: scripts/check_vast_local.py --train (real container)."""
import json
import sys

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


def test_a_dropped_vpn_keeps_the_box_but_never_over_the_cap(monkeypatch):
    monkeypatch.setattr(T, "disk_ok", lambda: True)
    assert T.silent(0, 3 * 3600, True, 5000) is None                    # three hours without contact: the training goes on
    assert "money" in T.silent(0, 100, True, 30) and "gone" in T.silent(3, 100, True, 5000)
    assert T.silent(0, 600, False, 5000) is None and "speed" in T.silent(0, 1300, False, 5000)
    monkeypatch.setattr(T, "disk_ok", lambda: False)
    assert "C:" in T.silent(0, 10, True, 5000)


def test_no_answer_from_vast_is_not_a_missing_box(monkeypatch):
    """Box 67801280: without the VPN a question to Vast hung for 90 s, and the program deleted a healthy box."""
    def hangs(*a, **k):
        raise T.subprocess.TimeoutExpired("vastai", 90)
    monkeypatch.setattr(T.V, "vast", hangs)
    assert T.missing(77, 2) == 0
    for rows, n in ((None, 0), ([], 3), ([{"id": 77, "actual_status": "running"}], 0), ([{"id": 77, "actual_status": "exited"}], 3)):
        monkeypatch.setattr(T.V, "vast", lambda *a, rows=rows, **k: rows)
        assert T.missing(77, 2) == n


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
