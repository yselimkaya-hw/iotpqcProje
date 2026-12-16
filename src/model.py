"""Analitik model (araştırma sorusu 2)."""

import math


def fragments(batch: int, reading_bytes: int, sig_bytes: int, fragment_bytes: int) -> int:
    """n = ceil((B*d + s) / f)"""
    return math.ceil((batch * reading_bytes + sig_bytes) / fragment_bytes)


def attempt_success(n: int, p: float) -> float:
    """q = (1-p)^(n+1): n parçanın ve ACK'in hepsi ulaşmalı."""
    return (1 - p) ** (n + 1)


def delivery_success(q: float, max_attempts: int) -> float:
    """En fazla K denemede başarı olasılığı: 1 - (1-q)^K"""
    return 1 - (1 - q) ** max_attempts


def expected_attempts(q: float, max_attempts: int) -> float:
    """Ortalama deneme sayısı, başarısız mesajlar (K deneme) dahil: (1-(1-q)^K) / q.

    K sonsuza giderken 1/q olur.
    """
    return delivery_success(q, max_attempts) / q if q > 0 else float(max_attempts)
