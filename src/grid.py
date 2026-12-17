"""Ölçüm ızgarasını (YAML) okur, yapılandırmalara açar ve süre tahmini yapar."""

import hashlib
import itertools
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from src import device
from src.config import Config
from src.model import queueing
from src.model.analytic import Costs

ROOT = Path(__file__).resolve().parent.parent
STARTUP_S = 2.0   # süreçleri başlatma, ağ ayarı vb.


@dataclass(frozen=True)
class Grid:
    configs: dict[str, Config]   # ad -> yapılandırma
    deadline_ms: float
    seed: int
    raw_dir: Path = ROOT / "data" / "raw"


def config_name(algorithm, batch, loss_pct, delay_ms, fragment_bytes) -> str:
    return f"{algorithm}_B{batch}_p{loss_pct}_D{delay_ms}_f{fragment_bytes}"


def derive_seed(seed: int, name: str) -> int:
    """Yapılandırmaya özel, tekrarlanabilir seed. Tek seed olsaydı hepsi aynı kayıpları görürdü."""
    return int(hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()[:8], 16)


def costs(cfg: Config) -> Costs:
    """Yapılandırmanın model girdileri: emülasyon varsa sensörün, yoksa bilgisayarın imza süresi."""
    impl = device.load().default(cfg.algorithm)
    return Costs(impl.signature_bytes, max(impl.pc_sign_ms, cfg.sign_emulation_ms),
                 impl.gateway_verify_ms, impl.signature_sizes)


def _selected(cfg: Config, select: dict) -> bool:
    """select altındaki [alt, üst] aralıkları; değerler analitik modelden hesaplanır."""
    # Seçim bilerek ortalama imza uzunluğuyla yapılır: hangi koşulların ölçüleceğini belirler,
    # sonucu değil. Uzunluk dağılımı kullanılsaydı tamamlanmış kampanyaların listesi değişirdi.
    service = queueing.service(cfg, replace(costs(cfg), sig_sizes=()))
    values = {"success": service.success_rate}
    if cfg.reading_interval_ms:
        values["rho"] = queueing.utilization(service.mean, cfg.batch, cfg.reading_interval_ms)
    return all(low <= values[key] < high for key, (low, high) in select.items())


def load(path: Path) -> Grid:
    """Izgara dosyasını okur. İsteğe bağlı anahtarlar:

    sign: sensor      -> gönderen, Cortex-M4 imzalama süresi kadar bekler (varsayılan: pc)
    select: {rho: [0.7, 1.0]} ya da {success: [0.95, 0.999]} -> yalnızca bu aralıktakiler
    frame_check: true -> parça 127 byte'lık 802.15.4 çerçevesine sığmıyorsa hata ver
    raw_dir           -> ham ölçüm klasörü (varsayılan data/raw)
    points: [[...]]   -> grid (bütün kombinasyonlar) yerine tek tek koşullar; sıra:
                         algoritma, B, kayıp, gecikme, parça boyutu
    repeats: 10       -> her yapılandırma 10 ayrı seed ile ölçülür; ada _r0 ... _r9 eklenir
    """
    raw = yaml.safe_load(Path(path).read_text())
    dev = device.load()
    order = ["algorithm", "batch", "loss_pct", "delay_ms", "fragment_bytes"]
    if "points" in raw:
        points = raw["points"]
        if any(len(values) != len(order) for values in points):
            raise ValueError(f"points satırları şu sırada olmalı: {', '.join(order)}")
    else:
        axes = raw["grid"]
        if set(axes) != set(order):
            raise ValueError(f"grid altında tam olarak şunlar olmalı: {', '.join(order)}")
        points = itertools.product(*(axes[key] for key in order))
    configs = {}
    for values in points:
        point = dict(zip(order, values))
        if raw.get("frame_check"):
            dev.check_fragment(point["fragment_bytes"])
        emulation = (round(dev.default(point["algorithm"]).sign_ms, 3)
                     if raw.get("sign", "pc") == "sensor" else 0.0)
        repeats = raw.get("repeats", 1)
        for r in range(repeats):
            name = config_name(**point) + (f"_r{r}" if repeats > 1 else "")
            cfg = Config(seed=derive_seed(raw["seed"], name), messages=raw["messages"],
                         timeout_ms=2 * point["delay_ms"] + raw["timeout_margin_ms"],
                         sign_emulation_ms=emulation, **point, **raw["fixed"])
            if _selected(cfg, raw.get("select", {})):
                configs[name] = cfg
    return Grid(configs, raw["deadline_ms"], raw["seed"], ROOT / raw.get("raw_dir", "data/raw"))


def estimate_seconds(cfg: Config) -> float:
    """Yapılandırmanın yaklaşık süresi (analitik model)."""
    service_ms = queueing.service(cfg, costs(cfg)).mean
    # Ağ yetişiyorsa süreyi okuma üretimi, yetişmiyorsa gönderim belirler.
    per_message_ms = max(service_ms, cfg.batch * cfg.reading_interval_ms)
    return cfg.messages * per_message_ms / 1000 + STARTUP_S
