"""Ham mesaj ve okuma kayıtlarından yapılandırma başına özet ölçüler hesaplar."""

import statistics

from src import model
from src.config import Config


def percentile(values: list[float], q: float) -> float:
    """q yüzdelik değeri (0-1). Ara değerler doğrusal hesaplanır (numpy'nin varsayılanı)."""
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (position - low) * (ordered[high] - ordered[low])


def service_ms(cfg: Config, m: dict) -> float:
    """Mesajın göndereni meşgul ettiği süre: imzalama + bütün denemeler.

    Önceki mesajı bekleme ve batch'in dolmasını bekleme dahil değildir.
    """
    last_created = int(m["first_reading_ns"]) + (cfg.batch - 1) * cfg.reading_interval_ms * 1e6
    start = last_created + float(m["queue_wait_ms"]) * 1e6
    if m["success"] == "True":
        end = int(m["ack_ns"])
    else:   # son denemenin zaman aşımı da beklenmiştir
        end = int(m["send_times_ns"].split(";")[-1]) + cfg.wait_ms(int(m["fragments"])) * 1e6
    return (end - start) / 1e6


def summarize(cfg: Config, messages: list[dict], readings: list[dict], deadline_ms: float) -> dict:
    """CSV'den okunan satırlardan (bütün değerler metin) tek bir özet satırı üretir.

    Gecikme ölçüleri yalnızca teslim edilen okumalar içindir; hiç teslim yoksa boştur.
    """
    delivered = {m["msg_id"] for m in messages if m["success"] == "True"}
    queue = {m["msg_id"]: float(m["queue_wait_ms"]) for m in messages}
    latencies = [float(r["latency_ms"]) for r in readings if r["msg_id"] in delivered]
    # Aşırı yükte kuyruk mesaj sayısıyla büyür; kuyruk hariç gecikme bundan etkilenmez.
    no_queue = [float(r["latency_ms"]) - queue[r["msg_id"]]
                for r in readings if r["msg_id"] in delivered]
    late = sum(x > deadline_ms for x in latencies)
    undelivered = len(readings) - len(latencies)
    sent = sum(int(m["bytes_sent"]) for m in messages)

    # Falcon'da n mesajdan mesaja değişebilir: model öngörüsü mesaj başına hesaplanır.
    qs = [model.attempt_success(int(m["fragments"]), cfg.loss_pct / 100) for m in messages]
    utilization = (statistics.mean(service_ms(cfg, m) for m in messages)
                   / (cfg.batch * cfg.reading_interval_ms)) if cfg.reading_interval_ms else None

    def stat(function, values):
        return round(function(values), 3) if values else ""

    return {
        "algorithm": cfg.algorithm, "batch": cfg.batch, "loss_pct": cfg.loss_pct,
        "delay_ms": cfg.delay_ms, "fragment_bytes": cfg.fragment_bytes,
        "messages": len(messages),
        "fragments_mean": round(statistics.mean(int(m["fragments"]) for m in messages), 2),
        "latency_mean_ms": stat(statistics.mean, latencies),
        "latency_median_ms": stat(statistics.median, latencies),
        "latency_p95_ms": stat(lambda v: percentile(v, 0.95), latencies),
        "latency_no_queue_mean_ms": stat(statistics.mean, no_queue),
        "success_rate": round(len(delivered) / len(messages), 4),
        "attempts_mean": round(statistics.mean(int(m["attempts"]) for m in messages), 3),
        "bytes_per_reading": round(sent / len(readings), 1),
        "bytes_per_delivered_reading": round(sent / len(latencies), 1) if latencies else "",
        "deadline_ms": deadline_ms,
        "deadline_miss_rate": round((late + undelivered) / len(readings), 4),
        # Kuyruk hariç kaçırma: analitik modelle karşılaştırmak için
        "deadline_miss_no_queue_rate": round(
            (sum(x > deadline_ms for x in no_queue) + undelivered) / len(readings), 4),
        "late_rate": round(late / len(readings), 4),
        "utilization": round(utilization, 3) if utilization is not None else "",
        "overloaded": utilization > 1 if utilization is not None else "",
        "model_success": round(statistics.mean(
            model.delivery_success(q, cfg.max_attempts) for q in qs), 4),
        "model_attempts": round(statistics.mean(
            model.expected_attempts(q, cfg.max_attempts) for q in qs), 3),
    }
