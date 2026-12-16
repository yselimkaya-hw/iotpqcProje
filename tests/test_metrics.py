import pytest

from src.config import Config
from src.metrics import percentile, summarize

CFG = Config(seed=1, algorithm="Ed25519", batch=2, reading_bytes=32, messages=2,
             reading_interval_ms=100, fragment_bytes=100, timeout_ms=150, max_attempts=2, port=1,
             delay_ms=0, loss_pct=10, rate_kbit=0)
MS = 1_000_000

# Elle hesaplanabilir örnek. Okumalar 0, 100 | 200, 300 ms'de üretilir.
# Mesaj 0: 100'de başlar, 2. denemede 2050'de ACK. Mesaj 1: 2050'de başlar, 2 denemede de başarısız.
MESSAGES = [
    {"msg_id": "0", "first_reading_ns": "0", "queue_wait_ms": "0.0", "fragments": "2",
     "attempts": "2", "send_times_ns": f"{100 * MS};{1900 * MS}", "bytes_sent": "300",
     "success": "True", "ack_ns": str(2050 * MS)},
    {"msg_id": "1", "first_reading_ns": str(200 * MS), "queue_wait_ms": "1750.0", "fragments": "2",
     "attempts": "2", "send_times_ns": f"{2050 * MS};{2200 * MS}", "bytes_sent": "300",
     "success": "False", "ack_ns": ""},
]
READINGS = [{"msg_id": "0", "latency_ms": "2050.0"}, {"msg_id": "0", "latency_ms": "1950.0"},
            {"msg_id": "1", "latency_ms": ""}, {"msg_id": "1", "latency_ms": ""}]


def test_percentile():
    assert percentile([3, 1, 2], 0.5) == 2
    assert percentile([0, 10], 0.95) == pytest.approx(9.5)
    assert percentile([7], 0.95) == 7


def test_summary_values():
    s = summarize(CFG, MESSAGES, READINGS, deadline_ms=2000)
    assert (s["latency_mean_ms"], s["latency_median_ms"], s["latency_p95_ms"]) == (2000, 2000, 2045)
    assert s["success_rate"] == 0.5 and s["attempts_mean"] == 2
    assert s["bytes_per_reading"] == 600 / 4 and s["bytes_per_delivered_reading"] == 600 / 2
    # 4 okumadan 1'i geç kaldı (2050 > 2000), 2'si hiç ulaşmadı
    assert s["late_rate"] == 0.25 and s["deadline_miss_rate"] == 0.75
    # hizmet süresi: (2050-100) ve (2200+150-2050) ms, ortalaması 1125; batch süresi 200
    assert s["utilization"] == pytest.approx(1125 / 200) and s["overloaded"] is True


def test_deadline_is_exclusive():
    assert summarize(CFG, MESSAGES, READINGS, deadline_ms=2050)["late_rate"] == 0


def test_nothing_delivered_leaves_latency_empty():
    s = summarize(CFG, MESSAGES[1:], READINGS[2:], deadline_ms=2000)
    assert s["latency_mean_ms"] == s["latency_p95_ms"] == s["bytes_per_delivered_reading"] == ""
    assert s["success_rate"] == 0 and s["deadline_miss_rate"] == 1 and s["late_rate"] == 0
