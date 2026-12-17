"""netem'in kayıp kararlarını yeniden hesaplar (çekirdek: net/sched/sch_netem.c, lib/random32.c).

Seed verildiğinde netem her paket için taus113 üretecinden bir sayı çeker ve sayı eşikten
küçükse paketi atar. Aynı hesabı burada yapınca, bir deneyde hangi paketin kaybolduğunu
ölçüm yapmadan biliriz. Böylece iki soru ayrılır:
  - Ölçülen kayıplar yalnızca netem'den mi geliyor, yoksa bizim kod da mesaj kaybediyor mu?
  - Model ile ölçümün farkı, seçilen seed'in rastlantısı mı?
Bütün işlemler numpy dizileriyle yapılır: tek çağrıda çok sayıda seed işlenebilir.
"""

import hashlib

import numpy as np

# taus113: (a, b, c, d) sabitleri ve başlangıç alt sınırları, s1..s4 için
_STEP = [(6, 13, 4294967294, 18), (2, 27, 4294967288, 2),
         (13, 21, 4294967280, 7), (3, 12, 4294967168, 13)]
_MINIMUM = [2, 8, 16, 128]
_MASK = 0xFFFFFFFF


def role_seed(seed: int, role: str) -> int:
    """scripts/net_set.sh içindeki derive_seed ile aynı: yön başına tohum."""
    return int(hashlib.sha256(f"{seed}:{role}".encode()).hexdigest()[:8], 16)


class Netem:
    """Bir yönün kayıp üreteci. seeds bir dizidir; her eleman bağımsız bir deneydir."""

    def __init__(self, seeds, loss_pct: float):
        seeds = np.asarray(seeds, dtype=np.uint64)
        mixed = (seeds ^ (seeds << np.uint64(10))) & np.uint64(_MASK)
        self.state = [np.where(mixed < m, mixed + np.uint64(m), mixed).astype(np.uint32)
                      for m in _MINIMUM]
        self.threshold = round(loss_pct / 100 * _MASK)   # tc'nin gönderdiği 32 bit oran
        self.loss = loss_pct > 0

    def lost(self, active=None) -> np.ndarray:
        """Sıradaki paket kayboldu mu? active verilirse yalnızca o deneylerde paket gönderilir."""
        new = [((s & np.uint32(c)) << np.uint32(d))
               ^ (((s << np.uint32(a)) ^ s) >> np.uint32(b))
               for s, (a, b, c, d) in zip(self.state, _STEP)]
        if not self.loss:   # kayıp %0 ise çekirdek sayı çekmez
            return np.zeros(new[0].shape, bool)
        value = new[0] ^ new[1] ^ new[2] ^ new[3]
        if active is None:
            self.state = new
            return value <= self.threshold
        self.state = [np.where(active, n, s) for n, s in zip(new, self.state)]
        return active & (value <= self.threshold)


def replay(fragment_counts, loss_pct: float, seeds, max_attempts: int) -> tuple[np.ndarray, np.ndarray]:
    """Protokolü netem'in kayıplarıyla baştan oynatır.

    fragment_counts: sırayla gönderilen mesajların parça sayıları.
    Döndürür: (deneme sayıları, teslim edildi mi), biçim (mesaj, seed).
    Bir deneme n parça gönderir; hepsi ulaşırsa alıcı bir ACK gönderir. ACK'i almayan gönderen
    mesajı baştan yollar. Seed'ler farklı sayıda deneme yaptığı için bitenler beklemede kalır.
    """
    seeds = list(seeds)
    forward = Netem([role_seed(s, "sensor") for s in seeds], loss_pct)
    backward = Netem([role_seed(s, "gateway") for s in seeds], loss_pct)
    attempts = np.zeros((len(fragment_counts), len(seeds)), int)
    delivered = np.zeros(attempts.shape, bool)
    for i, n in enumerate(fragment_counts):
        for _ in range(max_attempts):
            sending = ~delivered[i]
            if not sending.any():
                break
            attempts[i] += sending
            complete = sending.copy()
            for _ in range(n):   # kayıptan sonra da kalan parçalar gönderilir
                complete &= ~forward.lost(sending)
            delivered[i] |= complete & ~backward.lost(complete)
    return attempts, delivered
