"""Deney yapılandırmasını (TOML) okur ve tutarsız değerleri baştan reddeder."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from src.protocol import ALG_IDS, HEADER_BYTES

LOWER_HEADER_BYTES = 14 + 20 + 8   # Ethernet + IP + UDP; netem hızı bunları da sayar


@dataclass(frozen=True)
class Config:
    seed: int
    # [message]
    algorithm: str
    batch: int                  # B
    reading_bytes: int          # d
    messages: int
    reading_interval_ms: float
    # [transport]
    fragment_bytes: int         # f, başlık hariç
    timeout_ms: float
    max_attempts: int
    port: int
    # [network], hepsi tek yön; rate_kbit = 0: sınırsız
    delay_ms: float
    loss_pct: float
    rate_kbit: int
    # [sensor] 0'dan büyükse gönderen, imzalama bu kadar sürmüş gibi bekler (Cortex-M4 süresi)
    sign_emulation_ms: float = 0.0

    def __post_init__(self):
        def check(ok: bool, text: str) -> None:
            if not ok:
                raise ValueError(f"config: {text}")

        check(self.algorithm in ALG_IDS, f"bilinmeyen algoritma: {self.algorithm}")
        check(1 <= self.batch <= 65535, "batch 1-65535 olmalı")
        check(1 <= self.reading_bytes <= 65535, "reading_bytes 1-65535 olmalı")
        check(self.messages >= 1, "messages en az 1 olmalı")
        # reading_interval_ms = 0: okuma beklemeden arka arkaya gönderim (başarı ölçümü için)
        check(self.reading_interval_ms >= 0, "reading_interval_ms negatif olamaz")
        check(self.sign_emulation_ms >= 0, "sign_emulation_ms negatif olamaz")
        check(1 <= self.fragment_bytes <= 1400, "fragment_bytes 1-1400 olmalı")
        check(1 <= self.max_attempts <= 255, "max_attempts 1-255 olmalı")
        check(self.delay_ms >= 0 and 0 <= self.loss_pct <= 100 and self.rate_kbit >= 0,
              "network değerleri geçersiz")
        # Yoksa ACK yoldayken gereksiz yere yeniden gönderilir.
        check(self.timeout_ms > 2 * self.delay_ms, "timeout_ms, 2 * delay_ms'den büyük olmalı")

    def wait_ms(self, n: int) -> float:
        """Bir denemede ilk parçadan itibaren ACK için beklenecek süre.

        Parçalar netem kuyruğunda sırayla hatta basılır; bu süre n ile büyür. Sabit bir
        zaman aşımı büyük imzalarda mesaj daha yoldayken dolardı.
        """
        bits = n * (self.fragment_bytes + HEADER_BYTES + LOWER_HEADER_BYTES) * 8
        return (bits / self.rate_kbit if self.rate_kbit else 0.0) + self.timeout_ms


def load(path: Path) -> Config:
    raw = tomllib.loads(Path(path).read_text())
    return Config(seed=raw["seed"], **raw["message"], **raw["transport"], **raw["network"],
                  **raw.get("sensor", {}))


def dump(cfg: Config) -> str:
    """load() ile geri okunabilen TOML metni üretir (ölçüm ızgarası için)."""
    sections = {
        "message": ["algorithm", "batch", "reading_bytes", "messages", "reading_interval_ms"],
        "transport": ["fragment_bytes", "timeout_ms", "max_attempts", "port"],
        "network": ["delay_ms", "loss_pct", "rate_kbit"],
        "sensor": ["sign_emulation_ms"],
    }
    lines = [f"seed = {cfg.seed}"]
    for name, fields in sections.items():
        lines.append(f"\n[{name}]")
        for field in fields:
            value = getattr(cfg, field)
            lines.append(f'{field} = "{value}"' if isinstance(value, str) else f"{field} = {value}")
    return "\n".join(lines) + "\n"
