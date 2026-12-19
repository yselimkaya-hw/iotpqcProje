"""Loopback aktarıcısı: hız ve gecikme hesabı, saldırgan kararları."""

import random

import pytest

from src import demo, protocol_v2 as v2
from src.protocol import Header
from src.relay import Attacker, Link

CFG = demo.load_config()


def test_link_serializes_packets():
    link = Link(delay_ms=50, rate_kbit=250)
    # (58 + 42) byte * 8 / 250 kbit/s = 3,2 ms; ikinci paket birincinin arkasından
    assert link.arrival_ns(0, 58) == pytest.approx(3.2e6 + 50e6)
    assert link.arrival_ns(0, 58) == pytest.approx(6.4e6 + 50e6)
    assert link.arrival_ns(int(1e9), 58) == pytest.approx(1e9 + 3.2e6 + 50e6)   # hat boşalmış


def timeline(attack):
    return demo.Timeline(10, 10, 10, attack)


def test_loss_rate_follows_timeline():
    a = Attacker(CFG, timeline("surekli"), seed=1)
    assert a.state(5)[1] == pytest.approx(CFG["base_loss_pct"] / 100)
    assert a.state(15)[1] == pytest.approx(CFG["attacks"]["surekli"]["loss_pct"] / 100)
    assert a.state(25)[1] == pytest.approx(CFG["base_loss_pct"] / 100)


def test_pulsed_attack_is_off_in_second_half_period():
    a = Attacker(CFG, timeline("darbeli"), seed=1)
    period = CFG["attacks"]["darbeli"]["period_s"]
    assert a.state(10 + 0.5 * period)[1] > a.state(10 + 1.5 * period)[1]


def test_manual_command_overrides_timeline():
    a = Attacker(CFG, timeline("yok"), seed=1)
    a.manual, a.manual_since = "surekli", 3
    assert a.state(4)[0] == "surekli"


def test_targeted_attack_drops_at_most_one_fragment_per_attempt():
    cfg = {**CFG, "base_loss_pct": 0}
    a = Attacker(cfg, timeline("hedefli"), seed=2)
    hit = 0
    for msg in range(400):
        drops = sum(a.drop(15, v2.pack_data(Header(2, msg, 1, i, 28, 10), b"x" * 98), upstream=True)
                    for i in range(28))
        assert drops <= 1
        hit += drops
    assert hit / 400 == pytest.approx(CFG["attacks"]["hedefli"]["kill_attempt"], abs=0.08)


def test_attacker_is_reproducible():
    def run(seed):
        a = Attacker(CFG, timeline("surekli"), seed)
        rng = random.Random(0)
        return [a.drop(rng.uniform(0, 30), b"\x03" + bytes(20), True) for _ in range(500)]
    assert run(5) == run(5)
