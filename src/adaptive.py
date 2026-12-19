"""Çevrimiçi uyarlama: ağ koşulunu ACK'lerden tahmin eder, (algoritma, B) seçimini günceller.

Akış:  ACK / zaman aşımı -> LossEstimator, RttEstimator -> seçici -> Adapter (histerezis)

Güvenlik tabanı Adapter'a kurulurken verilir ve ağdan gelen hiçbir şey onu değiştiremez: saldırgan
kaybı artırarak yalnızca tabanın izin verdiği seçenekler arasında bir değişime yol açabilir.
"""

import math
from collections import deque
from dataclasses import dataclass
from typing import Callable

from src.model import analytic
from src.selector import Candidate, Condition, Settings, model_inputs


def round_condition(loss_pct: float, delay_ms: float) -> tuple[float, int]:
    """Tahmini yuvarlar: kayıp 0,25 puan, gecikme 10 ms. Tahmin zaten bundan hassas değil; yuvarlanmış
    koşul değişmedikçe seçim yeniden hesaplanmaz."""
    return min(100.0, round(4 * loss_pct) / 4), 10 * round(delay_ms / 10)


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


def attempt_limited(dev, scenario, settings: Settings, fragment_bytes: int):
    """Enerji sınırı için: (aday, kayıp %, D ms, en çok deneme K') -> (okuma başına enerji µJ, başarı).

    Selector'daki enerji hesabının aynısıdır, yalnızca K yerine K' kullanılır. K' küçüldükçe
    mesaj başına harcanan enerji azalır, teslim olasılığı da düşer: sınırın ödünleşimi budur.
    """
    def run(c: Candidate, loss_pct: float, delay_ms: float, k: int) -> tuple[float, float]:
        cfg, costs, _ = model_inputs(c.impl, c.batch, scenario,
                                     Condition(loss_pct, delay_ms, fragment_bytes), settings)
        energy = success = 0.0
        for g in analytic.size_groups(cfg, costs):
            q = analytic.attempt_success(g.n, loss_pct / 100)
            delivered = analytic.delivery_success(q, k)
            radio, sign = dev.energy_uj(c.impl, g.message_bytes, g.n,
                                        analytic.expected_attempts(q, k), delivered)
            energy += g.probability * (radio + sign)
            success += g.probability * delivered
        return energy / c.batch, success
    return run


class Adapter:
    """Seçimi tutar ve yalnızca gerektiğinde değiştirir.

    evaluate(p, D): koşul için bütün adayları veren işlev (analitik model).
    Kural:
      - Şimdiki seçim tahmin edilen koşulda kısıtları bozuyorsa hemen değiştir.
      - Yalnızca daha ucuz bir seçenek varsa histerezisin üç şartı da sağlanmalı.
      - Hiç uygun seçenek yoksa başarı oranı en yüksek olana geç (güvenlik tabanı yine geçerli).
      - Enerji sınırı verildiyse bu son durumda yalnızca okuma başına beklenen enerjisi sınırın
        altında kalan (aday, K') çiftleri arasından seçilir (_fallback).

    max_attempts: son kararın deneme sınırı; None, ayarlardaki K demektir.
    """

    def __init__(self, evaluate: Callable[[float, float], list[Candidate]], settings: Settings,
                 floor: int, ram_kb: int, hysteresis: Hysteresis,
                 energy_cap_uj: float | None = None, limited=None):
        self.evaluate, self.settings = evaluate, settings
        self.floor, self.ram_kb, self.hysteresis = floor, ram_kb, hysteresis
        self.energy_cap_uj, self.limited = energy_cap_uj, limited
        if energy_cap_uj is not None and limited is None:
            raise ValueError("enerji sınırı için attempt_limited() gerekir")
        self.max_attempts: int | None = None
        self.fallback = False
        self.current: Candidate | None = None
        self.pending, self.agreed, self.since_change = None, 0, 0
        self.changes = 0

    def _allowed(self, options: list[Candidate]) -> list[Candidate]:
        """Güvenlik tabanı ve RAM: koşul ne olursa olsun değişmeyen kısıtlar."""
        return [c for c in options if c.impl.nist_category >= self.floor
                and c.ram_bytes <= self.ram_kb * 1024]

    def _fallback(self, options: list[Candidate], loss_pct: float,
                  delay_ms: float) -> tuple[Candidate, int | None]:
        """Uygun seçenek yokken: (aday, deneme sınırı).

        Her iki durumda da önce kuyruğu kararlı (rho < 1) olanlar tercih edilir: kararsız bir seçimde
        gönderen takvimin gerisine düşer ve okumaların neredeyse hepsi geç kalır (canlı demoda görüldü:
        T_s = 0,1 s'de B = 5). rho, K deneme için hesaplanmıştır; K' < K iken gerçek yük daha küçüktür.
        Sınır yoksa: sonra başarısı en yüksek aday, K deneme (eşitlikte düşük rho).
        Sınır varsa: enerjisi sınırı aşmayan (aday, K') çiftlerinden başarısı en yüksek olan
        (eşitlikte ucuz olan). Hiçbiri sınırın altında değilse en ucuz aday ve tek deneme:
        sensör susmaz, böylece kayıp tahmini güncellenmeye devam eder.
        """
        if self.energy_cap_uj is None:
            return max(options, key=lambda c: (c.rho < 1, round(c.success_rate, 6), -c.rho)), None
        best, best_key = None, None
        for c in options:
            for k in range(1, self.settings.link["max_attempts"] + 1):
                energy, success = self.limited(c, loss_pct, delay_ms, k)
                key = (c.rho < 1, round(success, 6), -energy)
                if energy <= self.energy_cap_uj and (best_key is None or key > best_key):
                    best, best_key = (c, k), key
        if best is None:
            best = (min(options, key=lambda c: self.limited(c, loss_pct, delay_ms, 1)[0]), 1)
        return best

    def _switch(self, new: Candidate) -> Candidate:
        if self.current is not None and _key(new) != _key(self.current):
            self.changes += 1
            self.since_change = 0
        self.current, self.pending, self.agreed = new, None, 0
        return new

    def decide(self, loss_pct: float, delay_ms: float) -> Candidate:
        """Bir sonraki batch için seçim. Batch başlarken çağrılır."""
        self.since_change += 1
        self.max_attempts = None
        options = self._allowed(self.evaluate(loss_pct, delay_ms))
        feasible = [c for c in options if not c.violations(self.settings, self.floor, self.ram_kb)]
        self.fallback = not feasible           # canlı ekran ve kayıtlar için
        if not feasible:
            choice, self.max_attempts = self._fallback(options, loss_pct, delay_ms)
            return self._switch(choice)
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
