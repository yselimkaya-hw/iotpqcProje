"""Çevrimiçi uyarlama: ağ koşulunu ACK'lerden tahmin eder, (algoritma, B) seçimini günceller.

Akış:  ACK / zaman aşımı -> LossEstimator, RttEstimator -> seçici -> Adapter (histerezis)

Güvenlik tabanı Adapter'a kurulurken verilir ve ağdan gelen hiçbir şey onu değiştiremez: saldırgan
kaybı artırarak yalnızca tabanın izin verdiği seçenekler arasında bir değişime yol açabilir.
"""

import math
from collections import deque
from dataclasses import dataclass
from typing import Callable

from src.selector import Candidate, Settings


class LossEstimator:
    """Son denemelerin sonucundan tek yön kaybı p'yi tahmin eder (en büyük olabilirlik).

    Gönderen tek tek parçaları göremez; yalnızca denemenin ACK alıp almadığını bilir. n parçalı
    deneme q = (1-p)^(n+1) olasılıkla başarılıdır. Penceredeki denemelerin n'leri farklı olabilir
    (seçim değişince n de değişir), bu yüzden her deneme kendi n'i ile hesaba katılır.
    """

    def __init__(self, window: int):
        self.attempts: deque[tuple[int, bool]] = deque(maxlen=window)

    def add(self, n: int, attempts: int, delivered: bool) -> None:
        """Bir mesajın sonucu: son deneme dışındakiler başarısızdır."""
        self.attempts.extend([(n, False)] * (attempts - 1) + [(n, delivered)])

    def loss_pct(self) -> float | None:
        """Yüzde olarak p; henüz deneme yoksa None.

        x = ln(1-p) için log-olabilirlik: sum_ok (n+1)x + sum_hata ln(1 - e^{(n+1)x}).
        Türevi x'e göre azalandır; sıfır olduğu yer ikiye bölerek bulunur.
        """
        if not self.attempts:
            return None
        ok = sum(n + 1 for n, delivered in self.attempts if delivered)
        failed = [n + 1 for n, delivered in self.attempts if not delivered]
        if not failed:
            return 0.0
        if not ok:
            return 100.0
        low, high = -5.0, -1e-9          # p yaklaşık %99,3 ... %0
        for _ in range(40):
            x = (low + high) / 2
            slope = ok - sum(m / math.expm1(-m * x) for m in failed)
            low, high = (x, high) if slope > 0 else (low, x)
        return -100 * math.expm1(x)


class RttEstimator:
    """Tek yön gecikme D. ACK hangi denemeye ait olduğunu taşıdığı için yeniden gönderimde de
    ölçüm belirsiz değildir (Karn sorunu yoktur)."""

    def __init__(self, gain: float):
        self.gain = gain
        self.delay: float | None = None

    def add(self, rtt_ms: float, transmit_ms: float) -> None:
        """rtt_ms: denemenin başından ACK'e; transmit_ms: parçaların ve ACK'in hatta basılması."""
        sample = max(0.0, (rtt_ms - transmit_ms) / 2)
        self.delay = sample if self.delay is None else self.delay + self.gain * (sample - self.delay)


@dataclass(frozen=True)
class Hysteresis:
    min_gain_pct: float = 0.0
    confirm: int = 1
    dwell_messages: int = 0


class Adapter:
    """Seçimi tutar ve yalnızca gerektiğinde değiştirir.

    evaluate(p, D): koşul için bütün adayları veren işlev (analitik model).
    Kural:
      - Şimdiki seçim tahmin edilen koşulda kısıtları bozuyorsa hemen değiştir.
      - Yalnızca daha ucuz bir seçenek varsa histerezisin üç şartı da sağlanmalı.
      - Hiç uygun seçenek yoksa başarı oranı en yüksek olana geç (güvenlik tabanı yine geçerli).
    """

    def __init__(self, evaluate: Callable[[float, float], list[Candidate]], settings: Settings,
                 floor: int, ram_kb: int, hysteresis: Hysteresis):
        self.evaluate, self.settings = evaluate, settings
        self.floor, self.ram_kb, self.hysteresis = floor, ram_kb, hysteresis
        self.current: Candidate | None = None
        self.pending, self.agreed, self.since_change = None, 0, 0
        self.changes = 0

    def _allowed(self, options: list[Candidate]) -> list[Candidate]:
        """Güvenlik tabanı ve RAM: koşul ne olursa olsun değişmeyen kısıtlar."""
        return [c for c in options if c.impl.nist_category >= self.floor
                and c.ram_bytes <= self.ram_kb * 1024]

    def _switch(self, new: Candidate) -> Candidate:
        if self.current is not None and _key(new) != _key(self.current):
            self.changes += 1
            self.since_change = 0
        self.current, self.pending, self.agreed = new, None, 0
        return new

    def decide(self, loss_pct: float, delay_ms: float) -> Candidate:
        """Bir sonraki batch için seçim. Batch başlarken çağrılır."""
        self.since_change += 1
        options = self._allowed(self.evaluate(loss_pct, delay_ms))
        feasible = [c for c in options if not c.violations(self.settings, self.floor, self.ram_kb)]
        if not feasible:
            return self._switch(max(options, key=lambda c: (round(c.success_rate, 6), -c.rho)))
        best = min(feasible, key=lambda c: c.objective("enerji"))
        now = next((c for c in feasible if self.current and _key(c) == _key(self.current)), None)
        if now is None:
            return self._switch(best)          # ilk karar ya da şimdiki seçim artık uygulanamaz
        self.current = now                     # aynı seçim, güncel koşuldaki değerleriyle
        if _key(best) == _key(now):
            self.pending, self.agreed = None, 0
            return now
        self.agreed = self.agreed + 1 if self.pending == _key(best) else 1
        self.pending = _key(best)
        gain = 100 * (1 - best.objective("enerji") / now.objective("enerji"))
        h = self.hysteresis
        if gain >= h.min_gain_pct and self.agreed >= h.confirm and self.since_change > h.dwell_messages:
            return self._switch(best)
        return now


def _key(c: Candidate) -> tuple[str, str, int]:
    return c.impl.algorithm, c.impl.name, c.batch
