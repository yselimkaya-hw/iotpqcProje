from dataclasses import replace

import numpy as np
import pytest

from src.config import Config
from src.model import queueing as qu
from src.model.analytic import Costs

CFG = Config(seed=1, algorithm="Falcon-512", batch=5, reading_bytes=32, messages=1,
             reading_interval_ms=100, fragment_bytes=98, timeout_ms=150, max_attempts=10, port=1,
             delay_ms=50, loss_pct=10, rate_kbit=250)
COSTS = Costs(655, 134, 0.3)


def test_service_distribution():
    s = qu.service(CFG, COSTS)
    assert sum(s.probabilities) == pytest.approx(1)
    services, delivered = qu.sample_services(s, 400_000, seed=1)
    assert services.mean() == pytest.approx(s.mean, rel=0.01)
    assert services.var() / services.mean() ** 2 == pytest.approx(s.cs2, rel=0.02)
    assert delivered.mean() == pytest.approx(s.success_rate, abs=0.002)


def test_cs2_approaches_untruncated_formula():
    """K büyüyünce: c_s^2 = tau^2 (1-q) / (q(g+A) + (1-q)tau)^2 ve E[S] = g + A + (1/q-1)tau"""
    s = qu.service(replace(CFG, max_attempts=255), COSTS)
    q, base, tau = s.probabilities[0], s.values[0], s.values[1] - s.values[0]
    assert s.cs2 == pytest.approx(tau ** 2 * (1 - q) / (q * base + (1 - q) * tau) ** 2)
    assert s.mean == pytest.approx(s.unlimited_mean)


def test_truncation_matters_at_high_loss():
    s = qu.service(replace(CFG, loss_pct=30), COSTS)
    assert s.mean < s.unlimited_mean / 2 and s.success_rate < 0.5


def test_lindley_by_hand():
    # Periyot 10: W = 0, 5, 12, 0 (12 + 1 - 10 = 3 -> 4. mesaj 3 bekler)
    assert list(qu.lindley_waits(np.array([15., 17., 1., 9.]), 10)) == [0, 5, 12, 3]


def test_waits_grow_when_unstable():
    waits = qu.lindley_waits(np.full(100, 12.0), 10)
    assert waits[-1] == pytest.approx(99 * 2)            # mesaj başına E[S] - B*T_s
    assert qu.kingman_wait(1.2, 0.5, 12) == float("inf")


@pytest.mark.parametrize("rho,tolerance", [(0.8, 0.15), (0.9, 0.10)])
def test_approximations_against_lindley(rho, tolerance):
    s = qu.service(CFG, COSTS)
    services, _ = qu.sample_services(s, (40, 50_000), seed=2)
    exact = qu.lindley_waits(services, s.mean / rho).mean()
    assert qu.klb_wait(rho, s.cs2, s.mean) == pytest.approx(exact, rel=tolerance)
    assert qu.kingman_wait(rho, s.cs2, s.mean) > exact   # Kingman üst sınırdır


def test_on_time_rate():
    # Servis 150, periyot 500, deadline 350: okumalar 400+150, 300+150, 200+150, ... gecikir
    s, ok = np.full((1, 10), 150.0), np.ones((1, 10), bool)
    assert qu.on_time_rate(s, ok, 5, 100, 350) == pytest.approx(3 / 5)
    assert qu.on_time_rate(s, ~ok, 5, 100, 350) == 0
