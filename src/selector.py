"""Seçici: önce kısıtları sağlamayanları eler, kalanlar içinde hedefi en küçük yapanı seçer.

Kısıtlar (sırayla):
  güvenlik    NIST kategorisi >= taban
  RAM         imzalama stack'i + batch + imza + parça tamponu <= bütçe
  kararlılık  rho = E[S] / (B*T_s) < 1
  başarı      mesajların K deneme içinde teslim oranı >= min_success (varsayılan %99)
  deadline    okumaların deadline içinde teslim oranı >= %99 (batch bekleme ve kuyruk dahil)

Kuyruk, ölçülen servis örneklerinden değil MODEL dağılımından hesaplanır: koşul başına 30 ölçüm,
yük 1'e yakınken ortalama beklemeyi güvenilir vermeye yetmiyor (T_s = 1 s doğrulamasında görüldü).

Hedefler: enerji (ana hedef), byte (E_cycle = 0 özel durumu), gecikme (karşılaştırma için).
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

from src.config import Config
from src.device import Device, Implementation
from src.model import analytic, queueing

SCENARIO_FILE = Path(__file__).resolve().parent.parent / "configs" / "scenarios.yaml"
CONSTRAINTS = ["güvenlik", "RAM", "kararlılık", "başarı", "deadline"]
SAMPLES = (20, 5000)   # Lindley: bağımsız koşu sayısı x koşu başına mesaj


@dataclass(frozen=True)
class Scenario:
    name: str
    interval_ms: float
    deadline_ms: float


@dataclass(frozen=True)
class Condition:
    """Seçicinin değiştiremediği ağ koşulu."""
    loss_pct: float
    delay_ms: float
    fragment_bytes: int


@dataclass(frozen=True)
class Settings:
    scenarios: tuple[Scenario, ...]
    min_on_time: float
    min_success: float          # modelin başarı tahmini için eşik (güvenlik payı buraya konur)
    exclude: tuple[str, ...]    # ana raporda aday olmayan algoritmalar
    floors: tuple[int, ...]
    ram_budgets_kb: tuple[int, ...]
    conditions: tuple[Condition, ...]
    batches: tuple[int, ...]
    link: dict


def load_settings(path: Path = SCENARIO_FILE) -> Settings:
    raw = yaml.safe_load(Path(path).read_text())
    axes = raw["conditions"]
    return Settings(
        scenarios=tuple(Scenario(name, s["interval_ms"], s["deadline_ms"])
                        for name, s in raw["scenarios"].items()),
        min_on_time=raw["min_on_time"], min_success=raw["min_success"],
        exclude=tuple(raw.get("exclude", [])), floors=tuple(raw["nist_floors"]),
        ram_budgets_kb=tuple(raw["ram_budgets_kb"]),
        conditions=tuple(Condition(p, d, f) for f in axes["fragment_bytes"]
                         for d in axes["delay_ms"] for p in axes["loss_pct"]),
        batches=tuple(raw["batches"]), link=raw["link"])


@dataclass(frozen=True)
class Candidate:
    """Bir (uygulama, B) çiftinin belirli bir senaryo ve ağ koşulundaki tahmini değerleri."""
    impl: Implementation
    batch: int
    ram_bytes: int
    rho: float
    success_rate: float
    on_time: float | None       # kararsızsa ya da başarı yetersizse hesaplanmaz
    latency_ms: float           # teslim edilen okumaların ortalaması, kuyruk dahil
    radio_uj: float             # okuma başına
    sign_uj: float              # okuma başına
    radio_bytes: float          # okuma başına gönderilen radyo byte'ı
    listen_uj: float            # okuma başına ACK beklerken alıcıyı açık tutma (ana hedefte yok)

    def violations(self, settings: Settings, floor: int, ram_kb: int) -> tuple[str, ...]:
        failed = []
        if self.impl.nist_category < floor:
            failed.append("güvenlik")
        if self.ram_bytes > ram_kb * 1024:
            failed.append("RAM")
        if self.rho >= 1:
            failed.append("kararlılık")
        if self.success_rate < settings.min_success:
            failed.append("başarı")
        if self.on_time is not None and self.on_time < settings.min_on_time:
            failed.append("deadline")
        return tuple(failed)

    def objective(self, name: str, ratio_scale: float = 1.0) -> float:
        """ratio_scale: E_byte/E_cycle oranının config'deki değerin kaç katı olduğu."""
        if name == "enerji":
            return self.radio_uj * ratio_scale + self.sign_uj
        if name == "enerji+dinleme":
            return self.radio_uj + self.sign_uj + self.listen_uj
        if name == "byte":
            return self.radio_bytes
        if name == "gecikme":
            return self.latency_ms
        raise ValueError(name)


def model_inputs(impl: Implementation, batch: int, scenario: Scenario, cond: Condition,
                 settings: Settings) -> tuple[Config, analytic.Costs, queueing.Service]:
    """Adayın ağ yapılandırması, maliyetleri ve servis süresi dağılımı."""
    link = settings.link
    cfg = Config(seed=0, algorithm=impl.algorithm, batch=batch, reading_bytes=link["reading_bytes"],
                 messages=1, reading_interval_ms=scenario.interval_ms,
                 fragment_bytes=cond.fragment_bytes,
                 timeout_ms=2 * cond.delay_ms + link["timeout_margin_ms"],
                 max_attempts=link["max_attempts"], port=0, delay_ms=cond.delay_ms,
                 loss_pct=cond.loss_pct, rate_kbit=link["rate_kbit"])
    costs = analytic.Costs(impl.signature_bytes, impl.sign_ms, impl.gateway_verify_ms,
                           impl.signature_sizes)
    return cfg, costs, queueing.service(cfg, costs)


def evaluate(dev: Device, impl: Implementation, batch: int, scenario: Scenario, cond: Condition,
             settings: Settings) -> Candidate:
    """Adayı analitik modelle değerlendirir; kuyruk, model dağılımından Lindley ile hesaplanır."""
    cfg, costs, service = model_inputs(impl, batch, scenario, cond, settings)
    rho = queueing.utilization(service.mean, batch, scenario.interval_ms)

    # Deneme, byte ve enerji her parça sayısı için ayrı hesaplanır, olasılıkla ağırlıklandırılır.
    success = service.success_rate
    attempts = radio = radio_bytes = sign = 0.0
    for g in analytic.size_groups(cfg, costs):
        q = analytic.attempt_success(g.n, cond.loss_pct / 100)
        tries = analytic.expected_attempts(q, cfg.max_attempts)
        group_radio, sign = dev.energy_uj(impl, g.message_bytes, g.n, tries,
                                          analytic.delivery_success(q, cfg.max_attempts))
        attempts += g.probability * tries
        radio += g.probability * group_radio
        radio_bytes += g.probability * tries * dev.attempt_radio_bytes(g.message_bytes, g.n)
    # ACK bekleme: teslim edilen denemede RTT, başarısız denemelerde zaman aşımı payı kadar
    listen_ms = success * 2 * cond.delay_ms + (attempts - success) * cfg.timeout_ms

    on_time, latency = None, float("inf")
    if rho < 1 and success >= settings.min_on_time:
        services, delivered = queueing.sample_services(service, SAMPLES, seed=0)
        on_time = queueing.on_time_rate(services, delivered, batch, scenario.interval_ms,
                                        scenario.deadline_ms)
        waits = queueing.lindley_waits(services, batch * scenario.interval_ms)
        latency = (analytic.batch_wait_mean_ms(batch, scenario.interval_ms)
                   + float(np.mean((waits + services)[delivered])))
    ram = dev.ram_bytes(impl, batch, cfg.reading_bytes, cond.fragment_bytes)
    return Candidate(impl=impl, batch=batch, ram_bytes=ram, rho=rho, success_rate=success,
                     on_time=on_time, latency_ms=latency, radio_uj=radio / batch,
                     sign_uj=sign / batch,
                     radio_bytes=radio_bytes / batch,
                     listen_uj=listen_ms * dev.rx_mw / batch)


def candidates(dev: Device, scenario: Scenario, cond: Condition,
               settings: Settings) -> list[Candidate]:
    """Bütün PQC uygulamaları x batch boyutları. Ed25519 kuantuma dayanıklı olmadığı için yoktur."""
    dev.check_fragment(cond.fragment_bytes)
    return [evaluate(dev, impl, b, scenario, cond, settings)
            for impl in dev.implementations if impl.nist_category > 0 for b in settings.batches]


def select(options: list[Candidate], settings: Settings, floor: int, ram_kb: int,
           objective: str = "enerji", ratio_scale: float = 1.0) -> Candidate | None:
    """Kısıtları sağlayanlar içinde hedefi en küçük yapan aday; uygun aday yoksa None."""
    feasible = [c for c in options if not c.violations(settings, floor, ram_kb)]
    return min(feasible, key=lambda c: c.objective(objective, ratio_scale), default=None)


def explain_empty(options: list[Candidate], settings: Settings, floor: int,
                  ram_kb: int) -> tuple[list[str], dict[str, int]]:
    """Uygun aday yokken nedeni: (tek başına kaldırılsa çözüm açılan kısıtlar, kısıt -> elediği aday).

    İlk liste boşsa tek bir kısıtı gevşetmek yetmez. Bir aday birden fazla kısıta takılabilir.
    Kararsız adayların deadline'ı hesaplanamadığı için onlarda yalnızca "kararlılık" yazar.
    """
    failures = [c.violations(settings, floor, ram_kb) for c in options]
    alone = [name for name in CONSTRAINTS if (name,) in failures]
    return alone, {name: sum(name in f for f in failures) for name in CONSTRAINTS}
