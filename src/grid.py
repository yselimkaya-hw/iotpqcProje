"""Ölçüm ızgarasını (YAML) okur, yapılandırmalara açar ve süre tahmini yapar."""

import hashlib
import itertools
from dataclasses import dataclass
from pathlib import Path

import yaml

from src import model
from src.config import Config
from src.protocol import ACK_BYTES

# Yalnızca süre tahmini için: tipik imza boyutu (byte) ve bu bilgisayarda imzalama süresi (ms).
_SIGNATURE_BYTES = {"Falcon-512": 655, "ML-DSA-44": 2420, "ML-DSA-65": 3309,
                    "SLH-DSA-SHA2-128s": 7856, "Ed25519": 64}
_SIGN_MS = {"SLH-DSA-SHA2-128s": 490}
STARTUP_S = 2.0   # süreçleri başlatma, ağ ayarı vb.


@dataclass(frozen=True)
class Grid:
    configs: dict[str, Config]   # ad -> yapılandırma
    deadline_ms: float
    seed: int


def config_name(algorithm, batch, loss_pct, delay_ms, fragment_bytes) -> str:
    return f"{algorithm}_B{batch}_p{loss_pct}_D{delay_ms}_f{fragment_bytes}"


def derive_seed(seed: int, name: str) -> int:
    """Yapılandırmaya özel, tekrarlanabilir seed. Tek seed olsaydı hepsi aynı kayıpları görürdü."""
    return int(hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()[:8], 16)


def load(path: Path) -> Grid:
    raw = yaml.safe_load(Path(path).read_text())
    axes = raw["grid"]
    order = ["algorithm", "batch", "loss_pct", "delay_ms", "fragment_bytes"]
    if set(axes) != set(order):
        raise ValueError(f"grid altında tam olarak şunlar olmalı: {', '.join(order)}")
    configs = {}
    for values in itertools.product(*(axes[key] for key in order)):
        point = dict(zip(order, values))
        name = config_name(**point)
        configs[name] = Config(
            seed=derive_seed(raw["seed"], name), messages=raw["messages"],
            timeout_ms=2 * point["delay_ms"] + raw["timeout_margin_ms"],
            **point, **raw["fixed"])
    return Grid(configs, raw["deadline_ms"], raw["seed"])


def estimate_seconds(cfg: Config) -> float:
    """Yapılandırmanın yaklaşık süresi (analitik model)."""
    n = model.fragments(cfg.batch, cfg.reading_bytes, _SIGNATURE_BYTES[cfg.algorithm],
                        cfg.fragment_bytes)
    q = model.attempt_success(n, cfg.loss_pct / 100)
    success = model.delivery_success(q, cfg.max_attempts)
    failed_attempts = model.expected_attempts(q, cfg.max_attempts) - success
    ack_ms = (ACK_BYTES + 42) * 8 / cfg.rate_kbit if cfg.rate_kbit else 0
    delivered_ms = cfg.wait_ms(n) - cfg.timeout_ms + 2 * cfg.delay_ms + ack_ms
    service_ms = (_SIGN_MS.get(cfg.algorithm, 1) + failed_attempts * cfg.wait_ms(n)
                  + success * delivered_ms)
    # Ağ yetişiyorsa süreyi okuma üretimi, yetişmiyorsa gönderim belirler.
    per_message_ms = max(service_ms, cfg.batch * cfg.reading_interval_ms)
    return cfg.messages * per_message_ms / 1000 + STARTUP_S
