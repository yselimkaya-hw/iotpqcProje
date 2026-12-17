"""Seçicinin karşılaştırıldığı basit yöntemler: sabit seçimler ve kural tabanlı seçici."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.device import Device
from src.selector import Candidate, Condition, Scenario, Settings

BASELINE_FILE = Path(__file__).resolve().parent.parent / "configs" / "baselines.yaml"


@dataclass(frozen=True)
class Rule:
    low_loss_pct: float
    batch_by_loss: tuple[tuple[float, int], ...]   # (kayıp üst sınırı, en büyük B)


def load(path: Path = BASELINE_FILE) -> tuple[dict[str, tuple[str, int]], Rule]:
    """(yöntem adı -> (algoritma, B)), kural."""
    raw = yaml.safe_load(path.read_text())
    fixed = {f["name"]: (f["algorithm"], f["batch"]) for f in raw["fixed"]}
    rule = raw["rule"]
    return fixed, Rule(rule["low_loss_pct"], tuple((p, b) for p, b in rule["batch_by_loss"]))


def rule_choice(rule: Rule, dev: Device, scenario: Scenario, cond: Condition, settings: Settings,
                floor: int, ram_kb: int) -> tuple[str, int]:
    """Modelsiz, elle yazılmış kural. Önce algoritma, sonra B."""
    falcon = dev.default("Falcon-padded-512")
    falcon_fits = dev.ram_bytes(falcon, max(settings.batches), settings.link["reading_bytes"],
                                cond.fragment_bytes) <= ram_kb * 1024
    if floor >= 3:
        algorithm = "ML-DSA-65"
    elif floor == 2 or cond.loss_pct <= rule.low_loss_pct or not falcon_fits:
        algorithm = "ML-DSA-44"
    else:
        algorithm = "Falcon-padded-512"
    largest = next(b for limit, b in rule.batch_by_loss if cond.loss_pct <= limit)
    # En eski okuma batch dolana kadar (B-1)*T_s bekler; bu tek başına deadline'ı aşmamalı.
    batch = max(b for b in settings.batches
                if b <= largest and (b - 1) * scenario.interval_ms < scenario.deadline_ms)
    return algorithm, batch


def pick(options: list[Candidate], choice: tuple[str, int], ram_kb: int) -> Candidate:
    """(algoritma, B) için RAM'e sığan en ucuz uygulama; hiçbiri sığmıyorsa en az RAM isteyen."""
    mine = [c for c in options if (c.impl.algorithm, c.batch) == choice]
    fits = [c for c in mine if c.ram_bytes <= ram_kb * 1024]
    if fits:
        return min(fits, key=lambda c: c.objective("enerji"))
    return min(mine, key=lambda c: c.ram_bytes)
