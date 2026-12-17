import math
import random
from dataclasses import replace

import pytest

from src.config import Config
from src.model import analytic as a

CFG = Config(seed=1, algorithm="Falcon-512", batch=10, reading_bytes=32, messages=1,
             reading_interval_ms=100, fragment_bytes=100, timeout_ms=150, max_attempts=10, port=1,
             delay_ms=50, loss_pct=10, rate_kbit=250)
COSTS = a.Costs(sig_bytes=655, sign_ms=1, verify_ms=0.5)


def test_fragments_rounds_up_and_counts_overhead():
    assert a.fragments(10, 32, 655, 100) == 10                       # 975 byte
    assert a.fragments(10, 32, 680, 100) == 10                       # tam 1000 byte
    assert a.fragments(10, 32, 680, 100, overhead_bytes=1) == 11


def test_attempts_limits():
    assert a.expected_attempts(0.25) == 4 and a.expected_attempts(0) == math.inf
    assert a.expected_attempts(0.25, 1000) == pytest.approx(4)
    assert a.attempts_if_delivered(1.0, 10) == (1, 0)
    assert a.attempts_if_delivered(0.25, 1000)[0] == pytest.approx(4)
    assert a.attempts_if_delivered(1e-15, 10)[0] == pytest.approx(5.5)   # 1..10 eşit olası


def test_loss_free_latency_by_hand():
    p = a.predict(replace(CFG, loss_pct=0), COSTS, 2000)
    # 975 veri + 10 * (13+42) başlık = 1525 byte = 48.8 ms; ACK 48 byte = 1.536 ms
    assert p.latency_mean_ms == pytest.approx(450 + 1 + 48.8 + 50 + 0.5 + 1.536 + 50)
    assert p.success_rate == 1 and p.deadline_miss_rate == 0 and p.latency_std_ms == 0


def test_batch_wait_alone_can_miss_deadline():
    # Kayıpsız, B=10: gecikmeler ~152 + (0..900) ms. 600 ms'yi 500..900 bekleyen 5 okuma aşar.
    assert a.predict(replace(CFG, loss_pct=0), COSTS, 600).deadline_miss_rate == pytest.approx(0.5)


def test_prediction_matches_simulation():
    """Formüller, aynı varsayımlarla yapılan bağımsız bir simülasyonla uyuşmalı."""
    rng, pred = random.Random(0), a.predict(CFG, COSTS, 1000)
    fixed = 1 + 48.8 + 50 + 0.5 + 1.536 + 50
    latencies, attempts, missed, messages = [], 0, 0, 40000
    for _ in range(messages):
        k = next((k for k in range(1, 11) if all(rng.random() >= 0.1 for _ in range(11))), None)
        attempts += k or 10
        for i in range(10):
            lat = None if k is None else (9 - i) * 100 + fixed + (k - 1) * CFG.wait_ms(10)
            missed += lat is None or lat > 1000
            if lat is not None:
                latencies.append(lat)
    assert pred.success_rate == pytest.approx(len(latencies) / (10 * messages), abs=0.005)
    assert pred.attempts_mean == pytest.approx(attempts / messages, rel=0.02)
    assert pred.latency_mean_ms == pytest.approx(sum(latencies) / len(latencies), rel=0.01)
    assert pred.deadline_miss_rate == pytest.approx(missed / (10 * messages), abs=0.01)
