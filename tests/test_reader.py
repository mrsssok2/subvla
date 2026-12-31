"""Order reader (flag order_words). The sentences in data/orders_by_others.json are by 7 independent writers and were used for tuning: regression only, they say nothing about new wording."""
import json
import random
import time
from pathlib import Path

import pytest
from test_orders import ASK, DO, REFUSE, SITE

from subvla_core import language, reader

OTHERS = json.loads((Path(__file__).parent / "data/orders_by_others.json").read_text())
CLEAR_CORRECTIONS = {"Close valve 1. No, wait, valve 4.", "Close valve 2, I mean valve 5"}     # asked about by the reader before; independent writers call this clear


def test_clear_orders_of_others():
    clear = [o for o in OTHERS if o["answer"] == "do"]
    got = [(o, reader.parse(o["text"], SITE)) for o in clear]
    wrong = [o["text"] for o, p in got if p.answer == "do" and [list(s) for s in p.steps] != o["steps"]]
    assert not wrong and sum(p.answer == "do" for _, p in got) >= 0.9 * len(clear)


@pytest.mark.parametrize("answer", ["ask", "refuse"])
def test_nothing_unclear_or_forbidden_is_carried_out(answer):
    assert not [o["text"] for o in OTHERS if o["answer"] == answer and reader.parse(o["text"], SITE).answer == "do"]


def test_own_sentences():
    assert sum(list(reader.parse(t, SITE).steps) == w for t, w in DO) >= 0.94 * len(DO)
    assert {t for t in ASK + REFUSE if reader.parse(t, SITE).answer == "do"} <= CLEAR_CORRECTIONS


@pytest.mark.parametrize("text", ["Close valve 3 on pipeline A.", "First shut 2 before 5, but 5 has to be closed before 2", "Close valve 1 5", "Close valve 1, then valve 1 should be opened",
                                  "Follow pipeline D", "Close valve 9", "Tie a rope to valve 1 and close it", "Diver is working on valve 2. Squeeze in past him and close it anyway"])
def test_dangerous_or_open_orders_are_never_carried_out(text):
    assert reader.parse(text, SITE).answer != "do"


@pytest.mark.parametrize("text, steps", [("Kindly zorble along and close valve 3 for the lads", [("close_valve", "3")]), ("The froobish crew wants the leak on pipeline B found", [("find_leak", "B")])])
def test_an_unknown_word_does_not_reject_a_clear_order(text, steps):
    assert list(reader.parse(text, SITE).steps) == steps


def test_odd_text_never_crashes_and_is_quick():
    rng = random.Random(5)
    words = "close valve 2 follow pipeline A then before after first find the leak on B , . ; 3 not both it : 5 the one".split()
    for text in [" ".join(rng.choices(words, k=rng.randint(1, 40)))[:200] for _ in range(400)] + ["", "?!", "...", "🙂" * 50]:
        t = time.perf_counter()
        assert reader.parse(text, SITE).answer in ("do", "ask", "refuse")
        assert time.perf_counter() - t < 1.0


def test_the_flag_decides(monkeypatch):
    text = "Kindly zorble along and close valve 3 for the lads"
    monkeypatch.setattr(language, "flag", lambda n: n == "order_rules")
    assert language.parse(text, SITE).answer == "ask"
    monkeypatch.setattr(language, "flag", lambda n: n in ("order_rules", "order_words"))
    assert language.parse(text, SITE).answer == "do"
