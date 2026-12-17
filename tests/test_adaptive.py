"""Çevrimiçi tahmin ve histerezis."""

import random

import pytest

from src import device, selector
from src.adaptive import Adapter, Hysteresis, LossEstimator, RttEstimator
from src.selector import Condition

SET = selector.load_settings()
DEV = device.load().without(SET.exclude)
INDUSTRIAL = next(s for s in SET.scenarios if s.name == "endustriyel")


def options(p, d):
    return selector.candidates(DEV, INDUSTRIAL, Condition(p, d, 98), SET)


def adapter(floor=1, **hysteresis):
    return Adapter(options, SET, floor, 64, Hysteresis(**hysteresis))


def test_loss_estimate_closed_form():
    """Tek n varken tahmin p = 1 - (başarılı/deneme)^(1/(n+1)) olmalı."""
    e = LossEstimator(100)
    for attempts in (1, 2, 1):            # 4 deneme, 3 başarı
        e.add(10, attempts, True)
    assert e.loss_pct() == pytest.approx(100 * (1 - 0.75 ** (1 / 11)), abs=1e-4)


def test_loss_estimate_with_mixed_sizes():
    rng, e, p = random.Random(1), LossEstimator(20_000), 0.03
    for i in range(20_000):
        n = (11, 28)[i % 2]
        e.attempts.append((n, rng.random() < (1 - p) ** (n + 1)))
    assert e.loss_pct() == pytest.approx(3, abs=0.1)


def test_loss_estimate_extremes():
    e = LossEstimator(10)
    assert e.loss_pct() is None
    e.add(5, 1, True)
    assert e.loss_pct() == 0
    e = LossEstimator(10)
    e.add(5, 10, False)
    assert e.loss_pct() == 100


def test_delay_estimate():
    e = RttEstimator(0.5)
    e.add(110, 10)
    assert e.delay == 50
    e.add(210, 10)
    assert e.delay == 75


def test_infeasible_choice_is_left_at_once():
    a = adapter(min_gain_pct=50, confirm=5, dwell_messages=100)
    assert a.decide(1, 50).impl.algorithm == "ML-DSA-44"
    assert a.decide(5, 50).impl.algorithm == "Falcon-padded-512"   # histerezis beklenmez


def test_cheaper_choice_waits_for_hysteresis():
    a = adapter(min_gain_pct=10, confirm=3, dwell_messages=4)
    a.decide(5, 50)
    names = [a.decide(0, 50).impl.algorithm for _ in range(6)]
    assert names[:3] == ["Falcon-padded-512"] * 3 and names[-1] == "ML-DSA-44"
    assert a.changes == 1


@pytest.mark.parametrize("loss", [0, 2, 5, 20, 60, 100])
def test_no_loss_rate_breaks_the_security_floor(loss):
    """Saldırgan kaybı istediği kadar artırsın: taban 2'de kategori 1 seçilemez."""
    a = adapter(floor=2)
    a.decide(0, 50)
    assert a.decide(loss, 50).impl.nist_category >= 2
