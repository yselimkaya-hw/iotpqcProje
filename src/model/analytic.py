"""Analitik model (araştırma sorusu 2).

Varsayımlar:
  - Her paket, öncekilerden bağımsız olarak p olasılığıyla kaybolur (netem "loss random").
  - Tek bir parça kaybolursa bütün mesaj yeniden gönderilir; denemeler birbirini tamamlamaz.
  - Gecikme ve bant genişliği sabittir (jitter yok).
  - Falcon-512'nin imza uzunluğu mesajdan mesaja değişir, bu yüzden n de rastgeledir. Ama aynı
    mesajın bütün denemelerinde imza, dolayısıyla n AYNIDIR: önce n çekilir, sonra denemeler
    yapılır. Formüller her n için ayrı hesaplanıp olasılıklarıyla ağırlıklandırılır.
  - Her mesaj BOŞ bir göndericiye gelir: önceki mesajın bitmesini bekleme modelde YOKTUR.

Kullanılan semboller:
  B okuma sayısı, d okuma boyutu, s imza boyutu, f parça başına veri (byte)
  n parça sayısı, p tek yön kayıp olasılığı, K en fazla deneme sayısı
  T okuma aralığı, D tek yön gecikme, R bant genişliği
"""

import math
from dataclasses import dataclass

from src.config import LOWER_HEADER_BYTES, Config
from src.protocol import ACK_BYTES, HEADER_BYTES


# --- Parça sayısı ve deneme olasılıkları ---

def fragments(batch: int, reading_bytes: int, sig_bytes: int, fragment_bytes: int,
              overhead_bytes: int = 0) -> int:
    """n = ceil((B*d + s + başlık_yükü) / f)

    Mesaj f byte'lık parçalara bölünür; son parça dolu olmasa da bir parçadır, bu yüzden
    yukarı yuvarlanır. overhead_bytes, mesaja BİR KEZ eklenen başlıktır. Bizim protokolde 0'dır:
    13 byte'lık başlık her parçada ayrıca taşınır ve f'ye dahil değildir. O yük parça sayısını
    değil, parçanın hatta kalma süresini artırır (bkz. transmit_ms).
    """
    return math.ceil((batch * reading_bytes + sig_bytes + overhead_bytes) / fragment_bytes)


def attempt_success(n: int, p: float) -> float:
    """q = (1-p)^(n+1)

    Deneme ancak n parçanın HEPSİ ve ardından ACK ulaşırsa başarılıdır. Her birinin ulaşma
    olasılığı (1-p)'dir; bağımsız oldukları için n+1 olasılık çarpılır.
    """
    return (1 - p) ** (n + 1)


def delivery_success(q: float, max_attempts: int) -> float:
    """P(başarı) = 1 - (1-q)^K

    Mesaj ancak K denemenin hepsi başarısız olursa kaybedilir; bunun olasılığı (1-q)^K'dir.
    """
    return 1 - (1 - q) ** max_attempts


def expected_attempts(q: float, max_attempts: int | None = None) -> float:
    """Yapılan denemelerin ortalaması; başarısız mesajlar da (K deneme ile) dahildir.

    Sınır yoksa ilk başarıya kadar deneme sayısı geometrik dağılır ve ortalaması 1/q'dur.
    Sınır varsa E[min(N,K)] = sum_{k=1..K} P(N >= k) = sum (1-q)^(k-1) = (1 - (1-q)^K) / q.
    Gönderilen byte ve enerji hesabında bu değer kullanılır.
    """
    if max_attempts is None:
        return 1 / q if q > 0 else math.inf
    return delivery_success(q, max_attempts) / q if q > 0 else float(max_attempts)


def attempts_if_delivered(q: float, max_attempts: int) -> tuple[float, float]:
    """Yalnızca TESLİM EDİLEN mesajların deneme sayısı: (ortalama, standart sapma).

    Kesik geometrik dağılım: P(N=k | N<=K) = q(1-q)^(k-1) / (1-(1-q)^K), k = 1..K.
    Gecikme yalnızca teslim edilen mesajlarda ölçülebildiği için gecikme formülünde bu kullanılır.
    expected_attempts burada yanlış olurdu: hiç gecikmesi olmayan başarısız mesajları da sayar.
    q paydan ve paydadan sadeleşir; toplam bu yüzden q çok küçükken de kararlıdır.
    """
    weights = [(1 - q) ** (k - 1) for k in range(1, max_attempts + 1)]
    total = sum(weights)
    mean = sum(k * w for k, w in enumerate(weights, 1)) / total
    variance = sum((k - mean) ** 2 * w for k, w in enumerate(weights, 1)) / total
    return mean, math.sqrt(variance)


# --- Süreler (ms) ---

def transmit_ms(payload_bytes: int, packets: int, header_bytes: int, rate_kbit: float) -> float:
    """Paketlerin hatta basılma süresi = toplam bit / bant genişliği.

    Her pakete kendi başlığı ve 42 byte Ethernet+IP+UDP başlığı eklenir. bit / (kbit/s) = ms.
    """
    if not rate_kbit:
        return 0.0   # hız sınırı yok
    return (payload_bytes + packets * (header_bytes + LOWER_HEADER_BYTES)) * 8 / rate_kbit


def batch_wait_mean_ms(batch: int, interval_ms: float) -> float:
    """Ortalama batch bekleme = (B-1)/2 * T

    i. okuma (i = 0..B-1), batch'in son okumasını (B-1-i)*T kadar bekler. Bunların ortalaması
    0, T, ..., (B-1)T dizisinin ortalamasıdır.
    """
    return (batch - 1) / 2 * interval_ms


def attempt_ms(cfg: Config, n: int, message_bytes: int, verify_ms: float) -> float:
    """Başarılı denemenin süresi: parçaların basılması + D + doğrulama + ACK'in basılması + D"""
    return (transmit_ms(message_bytes, n, HEADER_BYTES, cfg.rate_kbit) + cfg.delay_ms + verify_ms
            + transmit_ms(0, 1, ACK_BYTES, cfg.rate_kbit) + cfg.delay_ms)


# --- Deadline ---

def deadline_miss(cfg: Config, q: float, fixed_ms: float, retry_ms: float,
                  deadline_ms: float) -> float:
    """Bir okumanın deadline'ı kaçırma (geç kalma ya da hiç ulaşmama) olasılığı.

    i. okuma, mesaj k. denemede ulaşırsa (B-1-i)*T + fixed_ms + (k-1)*retry_ms gecikir.
    k. denemede ulaşma olasılığı q(1-q)^(k-1)'dir. Zamanında ulaşma olasılığı, deadline'a sığan
    k değerlerinin olasılıkları toplamıdır; kaçırma bunun 1'e tümleyenidir. Sonuç, batch içindeki
    B okumanın ortalamasıdır. k > K terimleri hiç toplanmadığı için kayıp mesajlar da kaçırmadır.
    """
    on_time = 0.0
    for i in range(cfg.batch):
        waited = (cfg.batch - 1 - i) * cfg.reading_interval_ms
        for k in range(1, cfg.max_attempts + 1):
            if waited + fixed_ms + (k - 1) * retry_ms > deadline_ms:
                break
            on_time += q * (1 - q) ** (k - 1)
    return 1 - on_time / cfg.batch


# --- Hepsi bir arada ---

@dataclass(frozen=True)
class Costs:
    """Algoritmaya ve cihaza bağlı girdiler. Gecikme verisine uydurulmaz, ayrıca ölçülür."""
    sig_bytes: int
    sign_ms: float
    verify_ms: float
    sig_sizes: tuple[tuple[int, float], ...] = ()   # (uzunluk, olasılık); boşsa hep sig_bytes


@dataclass(frozen=True)
class SizeGroup:
    """Aynı sayıda parçaya bölünen mesajlar."""
    n: int
    probability: float
    message_bytes: float   # gruptaki ortalama mesaj boyutu


def size_groups(cfg: Config, costs: Costs) -> list[SizeGroup]:
    """İmza uzunluğu dağılımını parça sayısı (n) dağılımına çevirir.

    Örnek: B = 1, f = 98 iken Falcon-512 mesajlarının %40'ı 7, %60'ı 8 parçadır. Sabit uzunluklu
    imzalarda tek grup vardır.
    """
    readings = cfg.batch * cfg.reading_bytes
    by_n: dict[int, list[tuple[int, float]]] = {}
    for size, probability in costs.sig_sizes or ((costs.sig_bytes, 1.0),):
        n = fragments(cfg.batch, cfg.reading_bytes, size, cfg.fragment_bytes)
        by_n.setdefault(n, []).append((size, probability))
    groups = []
    for n, members in sorted(by_n.items()):
        total = sum(p for _, p in members)
        groups.append(SizeGroup(n, total, readings + sum(s * p for s, p in members) / total))
    return groups


@dataclass(frozen=True)
class Prediction:
    n: float                   # ortalama parça sayısı
    q: float                   # bir mesajın ilk denemesinin başarı olasılığı
    success_rate: float
    attempts_mean: float       # başarısızlar dahil
    latency_mean_ms: float     # yalnızca teslim edilenler, kuyruk hariç
    latency_std_ms: float      # mesajlar arası standart sapma (yalnızca deneme sayısından)
    deadline_miss_rate: float  # kuyruk hariç


def predict(cfg: Config, costs: Costs, deadline_ms: float) -> Prediction:
    """Beklenen gecikme = batch bekleme + imzalama + bir deneme + (E[deneme] - 1) * zaman aşımı

    Başarısız her deneme, bir sonrakine kadar tam bir zaman aşımı (cfg.wait_ms) bekletir. Son ve
    başarılı deneme ise yalnızca kendi süresi kadar sürer. Bu yüzden zaman aşımı (E-1) kez eklenir.

    İmza uzunluğu değişkense her n için bu hesap ayrı yapılır. Başarı, deneme ve deadline n'nin
    olasılığıyla ağırlıklandırılır; gecikme yalnızca teslim edilenlerde ölçüldüğü için ağırlığı
    olasılık * başarı'dır (az parçalı mesajlar teslim edilenler arasında biraz daha sıktır).
    """
    wait = batch_wait_mean_ms(cfg.batch, cfg.reading_interval_ms)
    mean_n = mean_q = success = attempts_mean = miss = 0.0
    latency_sum = latency_square_sum = 0.0
    for g in size_groups(cfg, costs):
        q = attempt_success(g.n, cfg.loss_pct / 100)
        fixed = costs.sign_ms + attempt_ms(cfg, g.n, g.message_bytes, costs.verify_ms)
        retry = cfg.wait_ms(g.n)
        attempts, attempts_std = attempts_if_delivered(q, cfg.max_attempts)
        delivered = delivery_success(q, cfg.max_attempts)
        latency, std = wait + fixed + (attempts - 1) * retry, attempts_std * retry
        mean_n += g.probability * g.n
        mean_q += g.probability * q
        success += g.probability * delivered
        attempts_mean += g.probability * expected_attempts(q, cfg.max_attempts)
        miss += g.probability * deadline_miss(cfg, q, fixed, retry, deadline_ms)
        latency_sum += g.probability * delivered * latency
        latency_square_sum += g.probability * delivered * (std ** 2 + latency ** 2)
    mean = latency_sum / success if success else math.inf
    variance = latency_square_sum / success - mean ** 2 if success else 0.0
    return Prediction(n=mean_n, q=mean_q, success_rate=success, attempts_mean=attempts_mean,
                      latency_mean_ms=mean, latency_std_ms=math.sqrt(max(0.0, variance)),
                      deadline_miss_rate=miss)
