"""Tahmin ile ölçümü karşılaştıran hata ölçüleri."""

import math
import statistics


def r2(measured: list[float], predicted: list[float]) -> float:
    """R² = 1 - SSE/SST. 1: kusursuz, 0: hep ortalamayı söylemek kadar iyi, negatif: daha kötü."""
    mean = statistics.fmean(measured)
    sse = sum((m - p) ** 2 for m, p in zip(measured, predicted))
    return 1 - sse / sum((m - mean) ** 2 for m in measured)


def mape(measured: list[float], predicted: list[float]) -> float:
    """Ortalama mutlak yüzde hata (%). Ölçümün 0 olduğu noktalarda tanımsızdır, onlar atlanır."""
    return 100 * statistics.fmean(abs(p - m) / m for m, p in zip(measured, predicted) if m)


def mae(measured: list[float], predicted: list[float]) -> float:
    """Ortalama mutlak hata (ölçümün kendi biriminde)."""
    return statistics.fmean(abs(p - m) for m, p in zip(measured, predicted))


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Bir oranın %95 güven aralığı (Wilson). 0 ve 1'e yakın oranlarda da geçerlidir."""
    rate, denominator = successes / total, 1 + z * z / total
    center = (rate + z * z / (2 * total)) / denominator
    half = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, center - half), min(1.0, center + half)
