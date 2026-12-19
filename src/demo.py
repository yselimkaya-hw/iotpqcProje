"""Canlı demo ve downgrade deneyinin ortak parçaları: ayarlar, model, anahtarlar, zaman çizelgesi, özet.

Bileşenler (her biri ayrı süreç):
  src/demo_sensor.py   uyarlamalı sensör: her mesajda (algoritma, B) seçer, imzalar, v2 ile gönderir
  src/demo_gateway.py  ağ geçidi: birleştirir, tabanı, tazeliği ve imzayı kontrol eder, HMAC'li ACK
  src/relay.py         loopback modunda bağlantı (kayıp, gecikme, hız) ve saldırgan
  scripts/demo.py      hepsini başlatır; canlı ekran scripts/demo_screen.py

Süreçler zamanı ortak bir başlangıca (t0, CLOCK_MONOTONIC, ns) göre ölçer; Linux'ta bu saat bütün
süreçlerde aynıdır. Kayıtlar koşu klasöründe JSON satırları olarak tutulur.
"""

import json
import os
import time
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from src import device, selector
from src.adaptive import Adapter, Hysteresis, attempt_limited, round_condition
from src.selector import Condition

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "configs" / "demo.yaml"


def load_config(path: Path = CONFIG) -> dict:
    raw = yaml.safe_load(Path(path).read_text())
    return {**raw["demo"], "security": raw["security"]}


def now_s(t0_ns: int) -> float:
    return (time.monotonic_ns() - t0_ns) / 1e9


class Model:
    """Analitik model: aday değerlendirme (yuvarlanmış koşulla, önbellekli) ve Adapter kurulumu."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.settings = selector.load_settings()
        self.dev = device.load().without(self.settings.exclude)
        self.scenario = next(s for s in self.settings.scenarios if s.name == cfg["scenario"])
        self._limited = attempt_limited(self.dev, self.scenario, self.settings, cfg["fragment_bytes"])
        self.options = cache(self._options)

    def _options(self, loss_pct: float, delay_ms: float):
        return selector.candidates(self.dev, self.scenario,
                                   Condition(loss_pct, delay_ms, self.cfg["fragment_bytes"]), self.settings)

    def evaluate(self, loss_pct: float, delay_ms: float):
        return self.options(*round_condition(loss_pct, delay_ms))

    def limited(self, c, loss_pct: float, delay_ms: float, k: int):
        return self._limited(c, loss_pct, delay_ms, k)

    def nominal_choice(self, floor: int):
        """Saldırısız koşuldaki (temel kayıp, D) optimum aday: dönüşün hedefi."""
        return selector.select(self.evaluate(self.cfg["base_loss_pct"], self.cfg["delay_ms"]),
                               self.settings, floor, self.cfg["ram_kb"])

    def nominal_energy_uj(self, floor: int) -> float:
        """Saldırısız optimumun okuma başına enerjisi, µJ (enerji sınırının tabanı)."""
        return self.nominal_choice(floor).objective("enerji")

    def adapter(self, floor: int, cap_multiple: float | None, hysteresis: bool) -> Adapter:
        cap = None if cap_multiple is None else cap_multiple * self.nominal_energy_uj(floor)
        h = Hysteresis(**self.cfg["hysteresis"]) if hysteresis else Hysteresis()
        return Adapter(self.evaluate, self.settings, floor, self.cfg["ram_kb"], h, cap, self.limited)

    def implementation(self, algorithm: str, name: str):
        return next(i for i in self.dev.implementations if (i.algorithm, i.name) == (algorithm, name))


@dataclass(frozen=True)
class Timeline:
    """Saldırısız -> saldırı -> dönüş. attack: configs/demo.yaml'daki saldırı adı, "yok" ya da "elle"."""
    normal_s: float
    attack_s: float
    recovery_s: float
    attack: str

    @property
    def total_s(self) -> float:
        return self.normal_s + self.attack_s + self.recovery_s

    def phase(self, t: float) -> str:
        if t < self.normal_s:
            return "normal"
        return "saldiri" if t < self.normal_s + self.attack_s else "donus"

    def scheduled_attack(self, t: float) -> str:
        """Zaman çizelgesine göre o anki saldırı ("elle" modunda hep "yok"; ekran tuşla açar)."""
        if self.attack in ("yok", "elle") or self.phase(t) != "saldiri":
            return "yok"
        return self.attack


def timeline(cfg: dict, attack: str) -> Timeline:
    t = cfg["timeline_s"]
    return Timeline(t["normal"], t["attack"], t["recovery"], attack)


def link_state(cfg: dict, attack: str, t_since_attack_start: float) -> tuple[float, float]:
    """(iki yönde kayıp olasılığı, hedefli düşürme olasılığı) o anki saldırıya göre."""
    base = cfg["base_loss_pct"] / 100
    if attack == "yok":
        return base, 0.0
    a = cfg["attacks"][attack]
    if "period_s" in a and int(t_since_attack_start / a["period_s"]) % 2 == 1:
        return base, 0.0                               # darbeli: kapalı yarı
    return a.get("loss_pct", cfg["base_loss_pct"]) / 100, a.get("kill_attempt", 0.0)


# --- anahtarlar ---

def make_keys(model: Model, folder: Path) -> None:
    """Her PQC algoritması için anahtar çifti ve paylaşılan HMAC anahtarı (koşu klasöründe).

    Gizli anahtarlar results/ altında kalır ve git'e girmez (.gitignore). Anahtar üretimi liboqs'un
    kendi rastgeleliğini kullanır, seed'lenmez; deney sonuçları anahtara bağlı değildir.
    """
    from src import signatures   # liboqs yalnızca gerektiğinde yüklensin
    folder.mkdir(parents=True, exist_ok=True)
    for alg in sorted({i.algorithm for i in model.dev.implementations if i.nist_category > 0}):
        public, secret = signatures.keygen(alg)
        (folder / f"{alg}.pk").write_bytes(public)
        (folder / f"{alg}.sk").write_bytes(secret)
    (folder / "hmac.key").write_bytes(os.urandom(32))


def read_keys(folder: Path, suffix: str) -> dict[str, bytes]:
    return {p.stem: p.read_bytes() for p in folder.glob(f"*.{suffix}")}


# --- kayıtlar ---

class JsonLog:
    """Satır başına bir JSON nesnesi; her satırdan sonra diske yazılır (ekran canlı okur)."""

    def __init__(self, path: Path):
        self.file = path.open("a", buffering=1)

    def write(self, **row) -> None:
        self.file.write(json.dumps(row, ensure_ascii=False) + "\n")

    def close(self) -> None:
        self.file.close()


def read_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def summarize(run_dir: Path, tl: Timeline, floor: int) -> dict:
    """Bir koşunun özeti (downgrade deneyinin metrikleri). Okumalar, mesajın imzalandığı ana göre
    evrelere ayrılır.

    below_floor_pct: saldırı penceresinde kategori 1 ile imzalanan okuma oranı ("tabanın altı":
        saldırısız seçim kategori 2 iken saldırganın sensörü kategori 1'e itmesi). Taban 2'de hep 0'dır.
    energy_ratio: saldırı penceresinde okuma başına enerji / saldırısız evredeki.
    recovery_s: saldırı bittikten sonra saldırısız optimuma (modelin temel kayıptaki seçimi) kalıcı dönüş süresi.
    normal_on_nominal_pct: saldırısız evrede o optimumla gönderilen okuma oranı (tahmin gürültüsünün ölçüsü).
    """
    sensor = read_log(run_dir / "sensor.jsonl")
    start = next(m for m in sensor if m.get("type") == "basla")
    messages = [m for m in sensor if m.get("type") == "mesaj"]
    gateway = read_log(run_dir / "gateway.jsonl")

    def phase_rows(name):
        return [m for m in messages if tl.phase(m["sign_t"]) == name]

    normal, attack, recovery = phase_rows("normal"), phase_rows("saldiri"), phase_rows("donus")

    def per_reading(rows):
        readings = sum(m["batch"] for m in rows)
        return sum(m["energy_uj"] for m in rows) / readings if readings else float("nan")

    readings = sum(m["batch"] for m in attack) or 1
    end = tl.normal_s + tl.attack_s

    def key(m):
        return m["algorithm"], m["implementation"], m["batch"]

    # Dönüş: saldırı bittikten sonra saldırısız optimuma KALICI olarak dönülen ilk mesajın anı
    base = start["nominal"]
    base = (base["algorithm"], base["implementation"], base["batch"])
    last_other = max((m["sign_t"] for m in recovery if key(m) != base), default=end)
    back = [m["sign_t"] for m in recovery if key(m) == base and m["sign_t"] >= last_other]
    recovery_s = round(min(back) - end, 1) if back else None      # None: koşu bitene kadar dönmedi
    relay = read_log(run_dir / "relay.jsonl")
    injected = relay[-1].get("injected", {}) if relay else {}
    rejected = {}
    for e in gateway:
        if e.get("type") == "red":
            rejected[e["reason"]] = rejected.get(e["reason"], 0) + 1
    return {
        "messages": len(messages),
        "normal_on_nominal_pct": round(100 * sum(m["batch"] for m in normal if key(m) == base)
                                       / max(1, sum(m["batch"] for m in normal)), 1),
        "below_floor_pct": round(100 * sum(m["batch"] for m in attack if m["category"] < 2) / readings, 2),
        "energy_normal_mj": round(per_reading(normal) / 1000, 3),
        "energy_attack_mj": round(per_reading(attack) / 1000, 3),
        "energy_ratio": round(per_reading(attack) / per_reading(normal), 2) if normal else None,
        "lost_pct": round(100 * sum(m["batch"] for m in attack if not m["delivered"]) / readings, 2),
        "late_pct": round(100 * sum(m["batch"] - m["on_time"] for m in attack if m["delivered"])
                          / readings, 2),
        "recovery_s": recovery_s,
        "changes": sum(key(a) != key(b) for a, b in zip(messages, messages[1:])),
        "forged_acks_rejected": messages[-1]["forged_acks"] if messages else 0,
        **{f"gateway_{k}": v for k, v in sorted(rejected.items())},
        **{f"attacker_{k}": v for k, v in sorted(injected.items())},
        "relay_lag_max_ms": relay[-1].get("lag_max_ms") if relay else None,
        "retries_per_message_attack": round(sum(m["attempts"] - 1 for m in attack) / max(1, len(attack)), 3),
    }
