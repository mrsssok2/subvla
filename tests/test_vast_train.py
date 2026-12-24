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


def test_steps_that_fit():
    assert T.choose(0.5, 6) == T.MOST and T.choose(5, 6) is None
    assert T.choose(1.2, 5.5) is None                # too slow: stop and report
    for s in (0.6, 0.9, 1.05):
        n = T.choose(s, 5.5)
        assert T.FEWEST <= n <= T.MOST and T.hours_for(n, s) <= 5.5
    assert T.save_every(300 / 0.9) == 300 and T.save_every(40) == 40
