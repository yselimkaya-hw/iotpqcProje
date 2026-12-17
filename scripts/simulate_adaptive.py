#!/usr/bin/env python3
"""Uyarlanabilir gönderenin ağsız benzetimi: saldırgan türleri x savunmalar (sudo gerekmez).

Kullanım: .venv/bin/python scripts/simulate_adaptive.py
Ayarlar: configs/adaptive.yaml

Bu bir ÖN ÇALIŞMADIR: paketler rastgele sayı üreteciyle kaybedilir, süreler analitik modeldendir.
Canlı deneyin (docs/demo_downgrade_plan.md) neyi göstermesi beklendiğini söyler, onun yerini tutmaz.

Çıktılar: results/adaptive_simulation.csv, results/figures/adaptive_timeline.pdf (ve en/)
"""

import math
import random
import statistics
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from src import device, experiment, selector  # noqa: E402
from src.adaptive import Adapter, Hysteresis, LossEstimator, RttEstimator  # noqa: E402
from src.model import analytic  # noqa: E402
from src.plotting import ALGORITHM_COLOR, INK, WIDTH, plt, save  # noqa: E402
from src.selector import Condition  # noqa: E402

SETTINGS = selector.load_settings()
DEV = device.load().without(SETTINGS.exclude)
CFG = yaml.safe_load((ROOT / "configs" / "adaptive.yaml").read_text())
SCENARIO = next(s for s in SETTINGS.scenarios if s.name == CFG["scenario"])
NONE, FULL = Hysteresis(), Hysteresis(**CFG["hysteresis"])

# politika -> (güvenlik tabanı, histerezis) ya da sabit (algoritma, B)
POLICIES = {
    "savunmasız (taban 1)": (1, NONE),
    "histerezis (taban 1)": (1, FULL),
    "taban 2": (2, NONE),
    "taban 2 + histerezis": (2, FULL),
    "sabit ML-DSA-44 B=10": ("ML-DSA-44", 10),
    "sabit Falcon B=5": ("Falcon-padded-512", 5),
}


@cache
def options(loss_pct: float, delay_ms: float):
    return selector.candidates(DEV, SCENARIO, Condition(loss_pct, delay_ms, CFG["fragment_bytes"]),
                               SETTINGS)


def evaluate(loss_pct: float, delay_ms: float):
    """Koşulu yuvarlar: tahmin zaten bundan hassas değil ve aynı hesap tekrarlanmaz."""
    return options(min(100.0, round(4 * loss_pct) / 4), 10 * round(delay_ms / 10))


def link(attack: dict, now_s: float) -> tuple[float, float]:
    """(tek yön kayıp, hedefli düşürme olasılığı)"""
    start, end = CFG["attack_s"]
    on = start <= now_s < end
    if on and "period_s" in attack:
        on = int((now_s - start) / attack["period_s"]) % 2 == 0
    if not on:
        return CFG["base_loss_pct"] / 100, 0.0
    return attack.get("loss_pct", CFG["base_loss_pct"]) / 100, attack.get("kill_attempt", 0.0)


def simulate(attack: dict, policy, seed: int) -> tuple[dict, list[dict]]:
    rng = random.Random(seed)
    adaptive = isinstance(policy[1], Hysteresis)
    if adaptive:
        chooser = Adapter(evaluate, SETTINGS, policy[0], CFG["ram_kb"], policy[1])
    else:
        impl = DEV.default(policy[0])
        fixed = next(c for c in evaluate(0, CFG["delay_ms"]) if (c.impl, c.batch) == (impl, policy[1]))
    loss, rtt = LossEstimator(CFG["estimator"]["window_attempts"]), RttEstimator(CFG["estimator"]["rtt_gain"])
    waiting, log = [], []           # waiting: sonucu henüz bilinmeyen mesajlar
    batch_start, free = 0.0, 0.0    # ms
    while batch_start < 1000 * CFG["duration_s"]:
        # Karar batch başlarken verilir ve yalnızca o ana kadar bitmiş mesajları bilir.
        for m in [m for m in waiting if m["end"] <= batch_start]:
            loss.add(m["n"], m["attempts"], m["delivered"])
            if m["delivered"]:
                rtt.add(2 * CFG["delay_ms"] + m["transmit"], m["transmit"])
            waiting.remove(m)
        estimate = loss.loss_pct()
        if adaptive:
            c = chooser.decide(0.0 if estimate is None else estimate,
                               CFG["delay_ms"] if rtt.delay is None else rtt.delay)
        else:
            c = fixed
        net, _, _ = selector.model_inputs(c.impl, c.batch, SCENARIO, Condition(
            0, CFG["delay_ms"], CFG["fragment_bytes"]), SETTINGS)
        size = c.batch * net.reading_bytes + c.impl.signature_bytes
        n = math.ceil(size / net.fragment_bytes)
        success_ms = analytic.attempt_ms(net, n, size, c.impl.gateway_verify_ms)

        ready = batch_start + c.batch * SCENARIO.interval_ms       # son okuma üretildi
        time, attempts, delivered = max(ready, free) + c.impl.sign_ms, 0, False
        while attempts < net.max_attempts and not delivered:
            attempts += 1
            p, kill = link(attack, time / 1000)
            # n parça + ACK; hedefli saldırgan denemeden tek parça düşürür, bu ona yeter
            delivered = all(rng.random() >= p for _ in range(n + 1)) and rng.random() >= kill
            time += success_ms if delivered else net.wait_ms(n)
        free = time
        radio, sign = DEV.energy_uj(c.impl, size, n, attempts, delivered)
        on_time = sum(delivered and time - (batch_start + (i + 1) * SCENARIO.interval_ms)
                      <= SCENARIO.deadline_ms for i in range(c.batch))
        log.append({"start_s": batch_start / 1000, "algorithm": c.impl.algorithm, "batch": c.batch,
                    "category": c.impl.nist_category, "energy": radio + sign, "on_time": on_time,
                    "estimate": estimate, "true": 100 * link(attack, batch_start / 1000)[0]})
        waiting.append({"n": n, "attempts": attempts, "delivered": delivered, "end": time,
                        "transmit": success_ms - 2 * CFG["delay_ms"]})
        batch_start = ready

    start, end = CFG["attack_s"]
    during = [m for m in log if start <= m["start_s"] < end]
    after = [m for m in log if m["start_s"] >= end]
    readings = sum(m["batch"] for m in during)
    first = log[0]
    # Saldırı bittikten sonra başlangıçtaki seçime kalıcı dönüş
    last_other = max((m["start_s"] for m in after if (m["algorithm"], m["batch"])
                      != (first["algorithm"], first["batch"])), default=end)
    keys = [(m["algorithm"], m["batch"]) for m in log]
    return {"energy_mj": sum(m["energy"] for m in during) / readings / 1000,
            "late_pct": 100 * (1 - sum(m["on_time"] for m in during) / readings),
            "category1_pct": 100 * sum(m["batch"] for m in during if m["category"] < 2) / readings,
            "changes": sum(a != b for a, b in zip(keys, keys[1:])),
            "recovery_s": last_other - end}, log


def draw(logs: dict, path: Path, t: dict) -> None:
    """Tek bir koşu: tahmin edilen kayıp ve seçilen algoritma."""
    fig, axes = plt.subplots(len(logs), 1, figsize=(WIDTH, 4.4), sharex=True, sharey=True,
                             layout="constrained")
    for ax, (title, log) in zip(axes, logs.items()):
        x = [m["start_s"] for m in log]
        ax.step(x, [m["true"] for m in log], where="post", color="#999999", lw=0.9, label=t["true"])
        ax.plot(x, [m["estimate"] for m in log], color=INK, lw=0.8, label=t["estimate"])
        for alg in ("ML-DSA-44", "Falcon-padded-512"):
            chosen = [m["start_s"] for m in log if m["algorithm"] == alg]
            ax.plot(chosen, [-1] * len(chosen), "|", color=ALGORITHM_COLOR[alg], ms=7, mew=1.2, label=alg)
        ax.set_title(t[title], color=INK)
        ax.set(ylim=(-2, 12), ylabel=t["loss"])
    axes[-1].set_xlabel(t["time"])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper center", ncols=4, frameon=False)
    save(fig, path)


TEXT = {"tr": {"true": "gerçek kayıp", "estimate": "tahmin", "loss": "Kayıp p (%)", "time": "Zaman (s)",
               "savunmasız (taban 1)": "Taban 1, histerezis yok", "histerezis (taban 1)": "Taban 1, histerezis",
               "taban 2 + histerezis": "Taban 2, histerezis"},
        "en": {"true": "true loss", "estimate": "estimate", "loss": "Loss p (%)", "time": "Time (s)",
               "savunmasız (taban 1)": "Floor 1, no hysteresis", "histerezis (taban 1)": "Floor 1, hysteresis",
               "taban 2 + histerezis": "Floor 2, hysteresis"}}


def main() -> None:
    rows, shown = [], {}
    for attack_name, attack in CFG["attacks"].items():
        for policy_name, policy in POLICIES.items():
            results = []
            for run in range(CFG["runs"]):
                # Aynı koşu numarası bütün politikalarda aynı seed'i kullanır
                result, log = simulate(attack, policy, CFG["seed"] + run)
                results.append(result)
                if run == 0 and attack_name == "darbeli" and policy_name in TEXT["tr"]:
                    shown[policy_name] = log
            rows.append({"attack": attack_name, "policy": policy_name, "runs": len(results),
                         **{k: round(statistics.fmean(r[k] for r in results), 3) for k in results[0]},
                         "energy_std_mj": round(statistics.stdev(r["energy_mj"] for r in results), 3)})
    experiment.write_csv(ROOT / "results" / "adaptive_simulation.csv", rows)
    for lang, t in TEXT.items():
        draw(shown, ROOT / "results" / "figures" / ("" if lang == "tr" else lang)
             / "adaptive_timeline.pdf", t)
    print(f"{'saldırı':<10}{'politika':<26}{'enerji mJ':>10}{'geç/kayıp %':>13}{'kategori 1 %':>14}"
          f"{'değişim':>9}{'toparlanma s':>14}   (enerji, geç, kategori: saldırı penceresi)")
    for r in rows:
        print(f"{r['attack']:<10}{r['policy']:<26}{r['energy_mj']:>10.2f}{r['late_pct']:>13.2f}"
              f"{r['category1_pct']:>14.1f}{r['changes']:>9.1f}{r['recovery_s']:>14.0f}")


if __name__ == "__main__":
    main()
