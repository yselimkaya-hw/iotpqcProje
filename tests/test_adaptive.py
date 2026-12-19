"""Çevrimiçi tahmin ve histerezis."""

import random

import pytest

from src import device, selector
from src.adaptive import Adapter, Hysteresis, LossEstimator, RttEstimator, attempt_limited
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


# --- Enerji sınırı ---

LIMITED = attempt_limited(DEV, INDUSTRIAL, SET, 98)


def test_limited_matches_selector_at_full_attempts():
    """K' = K iken sınırlı hesap seçicinin enerjisini ve başarısını aynen vermeli (her algoritma)."""
    for c in options(6, 50):
        energy, success = LIMITED(c, 6, 50, SET.link["max_attempts"])
        assert energy == pytest.approx(c.objective("enerji"))
        assert success == pytest.approx(c.success_rate)


def test_fewer_attempts_cost_less_and_deliver_less():
    c = next(c for c in options(6, 50) if c.impl.algorithm == "ML-DSA-44" and c.batch == 2)
    values = [LIMITED(c, 6, 50, k) for k in range(1, 11)]
    assert all(a[0] < b[0] and a[1] < b[1] for a, b in zip(values, values[1:]))


def capped(cap_uj):
    return Adapter(options, SET, 2, 64, Hysteresis(), cap_uj, LIMITED)


def test_cap_bounds_expected_energy_when_nothing_is_feasible():
    """Taban 2, %6 kayıp: uygun seçenek yok. Seçimin beklenen enerjisi sınırı aşmamalı."""
    for cap in (2_500, 6_000, 12_000):
        a = capped(cap)
        c = a.decide(6, 50)
        assert LIMITED(c, 6, 50, a.max_attempts)[0] <= cap


def test_no_cap_keeps_the_old_fallback():
    a, b = adapter(floor=2), capped(None)
    assert a.decide(6, 50) == b.decide(6, 50) and b.max_attempts is None


def test_cap_below_every_option_sends_once():
    a = capped(1.0)
    a.decide(6, 50)
    assert a.max_attempts == 1


def test_cap_does_not_touch_feasible_choices():
    a = capped(1.0)
    assert a.decide(1, 50).impl.algorithm == "ML-DSA-44" and a.max_attempts is None
