"""Sensör cihazı (Cortex-M4): imzalama süresi, enerji, RAM ve radyo çerçevesi.

Bütün sayılar configs/device.yaml'dan gelir ve şimdilik literatür değeridir (provisional).
"""

import csv
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import yaml

from src.protocol import ACK_BYTES, HEADER_BYTES

ROOT = Path(__file__).resolve().parent.parent
DEVICE_FILE = ROOT / "configs" / "device.yaml"


@dataclass(frozen=True)
class Implementation:
    """Bir imza algoritmasının belirli bir Cortex-M4 uygulaması."""
    algorithm: str
    name: str
    nist_category: int
    signature_bytes: int           # ortalama
    signature_max_bytes: int       # imza tamponu bu kadar yer ayırır
    signature_sizes: tuple[tuple[int, float], ...]   # (uzunluk, olasılık); boşsa sabit uzunluk
    sign_cycles: int
    sign_stack_bytes: int | None   # None: bilinmiyor
    sign_ms: float
    gateway_verify_ms: float       # alıcı kısıtlı değil: bilgisayarda ölçülen süre
    pc_sign_ms: float              # yalnızca koşu süresi tahmini için
    default: bool

    @property
    def label(self) -> str:
        return f"{self.algorithm} ({self.name})"


@dataclass(frozen=True)
class Device:
    implementations: tuple[Implementation, ...]
    cycle_uj: float      # E_cycle
    tx_byte_uj: float    # E_byte, gönderme
    rx_byte_uj: float    # E_byte, alma
    rx_mw: float         # alıcı açıkken güç (ACK bekleme duyarlılığı için)
    phy_bytes: int
    mac_bytes: int
    frag_first: int
    frag_next: int
    max_frame: int

    def default(self, algorithm: str) -> Implementation:
        return next(i for i in self.implementations if i.algorithm == algorithm and i.default)

    def without(self, algorithms) -> "Device":
        """Verilen algoritmalar aday listesinden çıkarılmış kopya."""
        return replace(self, implementations=tuple(i for i in self.implementations
                                                   if i.algorithm not in algorithms))

    # --- çerçeve ---

    def frame_bytes(self, fragment_bytes: int) -> int:
        """En büyük (son olmayan) parçanın MAC çerçevesi. PHY yükü 127 sınırına dahil değildir."""
        return self.mac_bytes + self.frag_next + HEADER_BYTES + fragment_bytes

    def check_fragment(self, fragment_bytes: int) -> None:
        if self.frame_bytes(fragment_bytes) > self.max_frame:
            largest = fragment_bytes - (self.frame_bytes(fragment_bytes) - self.max_frame)
            raise ValueError(f"f={fragment_bytes}: çerçeve {self.frame_bytes(fragment_bytes)} byte, "
                             f"sınır {self.max_frame}. En büyük f = {largest}")

    def attempt_radio_bytes(self, message_bytes: int, n: int) -> int:
        """Bir denemede havaya çıkan byte: mesaj + her parçada (PHY + MAC + bizim başlığımız)
        + 6LoWPAN parça başlıkları (ilk 4, sonrakiler 5; tek parçalık mesajda yoktur)."""
        sixlowpan = self.frag_first + (n - 1) * self.frag_next if n > 1 else 0
        return message_bytes + n * (self.phy_bytes + self.mac_bytes + HEADER_BYTES) + sixlowpan

    @property
    def ack_radio_bytes(self) -> int:
        return ACK_BYTES + self.phy_bytes + self.mac_bytes

    # --- enerji ve RAM ---

    def energy_uj(self, impl: Implementation, message_bytes: int, n: int, attempts: float,
                  success: float, cycle_scale: float = 1.0) -> tuple[float, float]:
        """Mesaj başına (radyo, imzalama) enerjisi, mikrojoule.

        radyo = deneme sayısı * bir denemenin byte'ı * E_tx + alınan ACK * E_rx
        Teslim edilen her mesajda tam bir ACK alınır; kaybolan ACK'ler sensöre hiç ulaşmaz.
        Mesaj bir kez imzalanır, yeniden gönderimde aynı imza kullanılır.
        """
        radio = (attempts * self.attempt_radio_bytes(message_bytes, n) * self.tx_byte_uj
                 + success * self.ack_radio_bytes * self.rx_byte_uj)
        return radio, impl.sign_cycles * self.cycle_uj * cycle_scale

    def ram_bytes(self, impl: Implementation, batch: int, reading_bytes: int,
                  fragment_bytes: int) -> int | None:
        """İmzalama stack'i + batch tamponu + imza tamponu + parça gönderim tamponu.

        İmza, yeniden gönderim için saklanır; uzunluğu değişkense tampon üst sınıra göre ayrılır. Gizli anahtarın flash'ta durduğu varsayılır.
        """
        if impl.sign_stack_bytes is None:
            return None
        return (impl.sign_stack_bytes + batch * reading_bytes + impl.signature_max_bytes
                + HEADER_BYTES + fragment_bytes)


def load_sizes(path: Path) -> tuple[tuple[int, float], ...]:
    """scripts/measure_signature_sizes.py çıktısını (uzunluk, olasılık) çiftlerine çevirir."""
    with path.open(newline="") as f:
        counts = [(int(r["signature_bytes"]), int(r["count"])) for r in csv.DictReader(f)]
    total = sum(c for _, c in counts)
    return tuple((size, c / total) for size, c in counts)


@cache
def load(path: Path = DEVICE_FILE) -> Device:
    raw = yaml.safe_load(path.read_text())
    cpu, radio = raw["cpu"], raw["radio"]
    implementations = tuple(
        Implementation(algorithm=alg, name=name, nist_category=a["nist_category"],
                       signature_bytes=a["signature_bytes"],
                       signature_max_bytes=a.get("signature_max_bytes", a["signature_bytes"]),
                       signature_sizes=(load_sizes(ROOT / a["signature_sizes"])
                                        if "signature_sizes" in a else ()),
                       sign_cycles=i["sign_cycles"],
                       sign_stack_bytes=i["sign_stack_bytes"],
                       sign_ms=1000 * i["sign_cycles"] / cpu["clock_hz"],
                       gateway_verify_ms=a["gateway_verify_ms"], pc_sign_ms=a["pc_sign_ms"],
                       default=i.get("default", False))
        for alg, a in raw["signatures"].items() for name, i in a["implementations"].items())
    byte_ms = 8 / radio["bitrate_kbit"]
    rx_mw = radio["rx_current_ma"] * radio["voltage_v"]
    return Device(
        implementations=implementations,
        # mA * V = mW; mW * ms = uJ; mW / Hz * 1000 = uJ / cycle
        cycle_uj=cpu["run_current_ma"] * cpu["voltage_v"] * 1000 / cpu["clock_hz"],
        tx_byte_uj=radio["tx_current_ma"] * radio["voltage_v"] * byte_ms,
        rx_byte_uj=rx_mw * byte_ms, rx_mw=rx_mw,
        phy_bytes=radio["phy_bytes"], mac_bytes=radio["mac_bytes"],
        frag_first=radio["sixlowpan_first_bytes"], frag_next=radio["sixlowpan_next_bytes"],
        max_frame=radio["max_frame_bytes"])
