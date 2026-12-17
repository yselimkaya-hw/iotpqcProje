"""Değişken imza uzunluğu (Falcon-512) ve sabit uzunluklu sürümü."""

import random
from dataclasses import replace

import pytest

from src import device
from src.config import Config
from src.model import analytic, queueing

DEV = device.load()
FALCON, PADDED = DEV.default("Falcon-512"), DEV.default("Falcon-padded-512")
CFG = Config(seed=1, algorithm="Falcon-512", batch=1, reading_bytes=32, messages=1,
             reading_interval_ms=1000, fragment_bytes=98, timeout_ms=70, max_attempts=10, port=1,
             delay_ms=10, loss_pct=20, rate_kbit=250)
COSTS = analytic.Costs(655, 134, 0.3, FALCON.signature_sizes)


def test_measured_distribution():
    sizes = FALCON.signature_sizes
    assert sum(p for _, p in sizes) == pytest.approx(1)
    assert sum(s * p for s, p in sizes) == pytest.approx(FALCON.signature_bytes, abs=0.5)
    assert max(s for s, _ in sizes) <= FALCON.signature_max_bytes
    assert PADDED.signature_sizes == () and PADDED.signature_bytes == 666


def test_groups_by_hand():
    # 32 + 654 = 686 = 7 * 98: 654 byte ve altı 7 parça, üstü 8 parça
    costs = replace(COSTS, sig_sizes=((650, 0.25), (654, 0.25), (655, 0.5)))
    assert analytic.size_groups(CFG, costs) == [analytic.SizeGroup(7, 0.5, 684),
                                                analytic.SizeGroup(8, 0.5, 687)]


def test_success_is_weighted_average():
    seven, eight = (analytic.delivery_success(analytic.attempt_success(n, 0.2), 10) for n in (7, 8))
    share = sum(p for s, p in FALCON.signature_sizes if s <= 654)
    expected = share * seven + (1 - share) * eight
    assert analytic.predict(CFG, COSTS, 2000).success_rate == pytest.approx(expected)
    assert queueing.service(CFG, COSTS).success_rate == pytest.approx(expected)


def test_mixture_matches_simulation():
    """Uzunluk mesaj başına BİR kez çekilir, bütün denemelerde aynı kalır."""
    rng, messages = random.Random(0), 60_000
    sizes, weights = zip(*FALCON.signature_sizes)
    tries = services = ok = latency = 0.0
    for size in rng.choices(sizes, weights, k=messages):
        n = analytic.fragments(1, 32, size, 98)
        q = 0.8 ** (n + 1)
        k = next((k for k in range(1, 11) if rng.random() < q), None)
        last = analytic.attempt_ms(CFG, n, 32 + size, COSTS.verify_ms)
        time = 134 + ((k - 1) * CFG.wait_ms(n) + last if k else 10 * CFG.wait_ms(n))
        tries, services, ok = tries + (k or 10), services + time, ok + bool(k)
        latency += time if k else 0
    p, s = analytic.predict(CFG, COSTS, 2000), queueing.service(CFG, COSTS)
    assert p.success_rate == pytest.approx(ok / messages, abs=0.005)
    assert p.attempts_mean == pytest.approx(tries / messages, rel=0.01)
    assert p.latency_mean_ms == pytest.approx(latency / ok, rel=0.01)
    assert s.mean == pytest.approx(services / messages, rel=0.01)
    assert sum(s.probabilities) == pytest.approx(1)


def test_buffer_is_sized_for_the_longest_signature():
    assert DEV.ram_bytes(FALCON, 1, 32, 98) == 41952 + 32 + 752 + 13 + 98
    assert DEV.ram_bytes(PADDED, 1, 32, 98) == 41952 + 32 + 666 + 13 + 98
