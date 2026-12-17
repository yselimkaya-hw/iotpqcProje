"""Kuyruk modeli: servis süresi, kararlılık ve önceki mesajı bekleme süresi.

Gönderen bir mesajı bitirmeden sonrakine başlamaz; yani tek sunuculu bir kuyruktur. Mesajlar
tam B*T_s aralıkla gelir (belirlenimci geliş, D), servis süresi S rastgeledir (G): D/G/1.

  g: imzalama süresi (sensörde)     A: başarılı bir denemenin süresi
  tau: başarısız denemenin zaman aşımı (cfg.wait_ms)     K: en fazla deneme
"""

import math
from dataclasses import dataclass

import numpy as np

from src.config import Config
from src.model import analytic


@dataclass(frozen=True)
class Service:
    """Servis süresinin dağılımı. values[k]: k başarısız denemeden sonraki süre.

    k = 0..K-1: (k+1). denemede teslim, S = g + k*tau + A,  olasılık q(1-q)^k
    k = K     : vazgeçildi,             S = g + K*tau,      olasılık (1-q)^K

    İmza uzunluğu değişkense (Falcon-512) bu K+1 değer her parça sayısı n için ayrı yazılır ve
    olasılıkları P(n) ile çarpılır: dağılım, n'ye göre ağırlıklı bir karışımdır.
    """
    values: tuple[float, ...]
    probabilities: tuple[float, ...]
    delivered: tuple[bool, ...]   # o durumda mesaj teslim edildi mi
    unlimited_mean: float         # K sınırı olmasaydı E[S]; q = 0 ise sonsuz

    @property
    def success_rate(self) -> float:
        """sum_n P(n) * [1 - (1-q_n)^K]"""
        return 1 - sum(p for p, ok in zip(self.probabilities, self.delivered) if not ok)

    @property
    def mean(self) -> float:
        """E[S] = g + P(başarı)*A + E[başarısız deneme]*tau

        E[başarısız deneme] = sum_{k=1..K} (1-q)^k = E[min(N,K)] - P(başarı). Sınırsız durumda
        g + A + (1/q - 1)*tau olur. Sınır varken 1/q kullanmak, vazgeçilen mesajlara hiç
        harcanmayan zamanı da sayar ve yükü olduğundan büyük gösterir.
        """
        return sum(p * s for p, s in zip(self.probabilities, self.values))

    @property
    def cs2(self) -> float:
        """c_s^2 = Var[S] / E[S]^2 (değişim katsayısının karesi).

        Türetim: S'deki tek rastgelelik başarısız deneme sayısı F'dir.
        Sınırsız durumda F geometriktir, P(F=k) = q(1-q)^k:
            E[F] = (1-q)/q,   Var[F] = (1-q)/q^2
            S = (g + A) + tau*F  =>  Var[S] = tau^2 (1-q)/q^2
            c_s^2 = tau^2 (1-q) / (q*(g+A) + (1-q)*tau)^2
        K sınırı varken F, K'de kesilir ve F = K iken A harcanmaz. Sonlu sayıda olası değer
        olduğu için Var[S] = sum P(F=k) (S_k - E[S])^2 toplamı doğrudan (yaklaşıksız) alınır.
        g sabit olduğu için varyansa girmez, ama E[S]'yi büyüterek c_s'yi küçültür.
        """
        mean = self.mean
        variance = sum(p * (s - mean) ** 2 for p, s in zip(self.probabilities, self.values))
        return variance / mean ** 2


def service(cfg: Config, costs: analytic.Costs) -> Service:
    """Yapılandırmanın servis süresi dağılımı. costs.sign_ms sensördeki imzalama süresidir."""
    values, probabilities, delivered, unlimited = [], [], [], 0.0
    k_max = cfg.max_attempts
    for g in analytic.size_groups(cfg, costs):
        q = analytic.attempt_success(g.n, cfg.loss_pct / 100)
        attempt = analytic.attempt_ms(cfg, g.n, g.message_bytes, costs.verify_ms)
        tau = cfg.wait_ms(g.n)
        for k in range(k_max + 1):
            ok = k < k_max
            values.append(costs.sign_ms + k * tau + (attempt if ok else 0))
            probabilities.append(g.probability * (1 - q) ** k * (q if ok else 1))
            delivered.append(ok)
        unlimited += g.probability * (costs.sign_ms + attempt + (1 / q - 1) * tau
                                      if q > 0 else math.inf)
    return Service(tuple(values), tuple(probabilities), tuple(delivered), unlimited)


def utilization(mean_service: float, batch: int, interval_ms: float) -> float:
    """rho = E[S] / (B*T_s): bir mesajın servis süresi / iki mesaj arası süre.

    rho < 1: gönderen ortalamada yetişir, kuyruk sonlu bir ortalamaya oturur (kararlı).
    rho >= 1: her mesaj kuyruğu ortalama E[S] - B*T_s kadar uzatır; ortalama bekleme yoktur.
    """
    return mean_service / (batch * interval_ms)


def kingman_wait(rho: float, cs2: float, mean_service: float) -> float:
    """Kingman: W = rho/(1-rho) * (c_a^2 + c_s^2)/2 * E[S],  c_a = 0.

    c_a = 0'dır, çünkü mesajlar sabit aralıkla gelir. Formül ağır yükte (rho -> 1) doğruya
    yaklaşır; hafif yükte bir ÜST SINIRDIR ve gerçek bekleme 0 iken bile pozitif çıkar.
    """
    return rho / (1 - rho) * cs2 / 2 * mean_service if rho < 1 else math.inf


def klb_wait(rho: float, cs2: float, mean_service: float) -> float:
    """Krämer ve Langenbach-Belz (1976) düzeltmesi: Kingman * exp(-2(1-rho)/(3 rho c_s^2)).

    Düzenli gelişlerde (c_a < 1) hafif yükte beklemenin neredeyse sıfır olmasını yakalar.
    Genel çarpan exp(-2(1-rho)(1-c_a^2)^2 / (3 rho (c_a^2+c_s^2))) içinde c_a = 0 konmuştur.
    """
    if rho >= 1:
        return math.inf
    if cs2 == 0:
        return 0.0   # sabit servis, sabit geliş, rho < 1: hiç beklenmez
    return kingman_wait(rho, cs2, mean_service) * math.exp(-2 * (1 - rho) / (3 * rho * cs2))


def lindley_waits(services: np.ndarray, period_ms: float) -> np.ndarray:
    """Lindley özyinelemesi: W_1 = 0, W_{m+1} = max(0, W_m + S_m - B*T_s).

    Bir mesaj, öncekinin beklemesi ve servisi gelişler arası süreyi aştığı kadar bekler.
    Eşdeğeri: X = kümülatif toplam(S - B*T_s) için W_{m+1} = X_m - min(0, X_1..X_m).
    Son eksen mesaj sırasıdır; önceki eksenler bağımsız koşular olabilir.
    """
    walk = np.cumsum(services - period_ms, axis=-1)
    walk = np.concatenate([np.zeros(walk.shape[:-1] + (1,)), walk[..., :-1]], axis=-1)
    return walk - np.minimum.accumulate(walk, axis=-1)


def sample_services(service_: Service, size, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Dağılımdan servis süreleri çeker: (süreler, teslim edildi mi)."""
    rng = np.random.default_rng(seed)
    k = np.searchsorted(np.cumsum(service_.probabilities)[:-1], rng.random(size), side="right")
    return np.asarray(service_.values)[k], np.asarray(service_.delivered)[k]


def on_time_rate(services: np.ndarray, delivered: np.ndarray, batch: int, interval_ms: float,
                 deadline_ms: float) -> float:
    """Okumaların deadline içinde teslim edilme oranı (kuyruk dahil).

    Batch'teki i. okuma (B-1-i)*T_s + W + S gecikir. Teslim edilmeyen okuma geç sayılır.
    """
    latency = lindley_waits(services, batch * interval_ms) + services
    # Batch'in en yeni j okuması, j*T_s <= deadline - latency olduğu sürece zamanındadır.
    on_time = np.clip(np.floor((deadline_ms - latency) / interval_ms) + 1, 0, batch)
    return float(np.mean(np.where(delivered, on_time, 0)) / batch)
