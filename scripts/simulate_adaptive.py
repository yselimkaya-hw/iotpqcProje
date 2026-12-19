#!/usr/bin/env python3
"""Uyarlanabilir gönderenin ağsız benzetimi: saldırgan türleri x savunmalar (sudo gerekmez).

Kullanım: .venv/bin/python scripts/simulate_adaptive.py
Ayarlar: configs/adaptive.yaml

Bu bir ÖN ÇALIŞMADIR: paketler rastgele sayı üreteciyle kaybedilir, süreler analitik modeldendir.
Canlı deneyin (docs/demo_downgrade_plan.md) neyi göstermesi beklendiğini söyler, onun yerini tutmaz.

Enerji sınırı (energy_cap_multiples): uygun seçenek kalmayınca okuma başına beklenen enerji, saldırısız
koşuldaki optimumun bu katlarını aşamaz (src/adaptive.py, Adapter._fallback).

Çıktılar: results/adaptive_simulation.csv, results/adaptive_energy_cap.csv,
results/figures/adaptive_timeline.pdf, results/figures/adaptive_energy_cap.pdf (ve en/)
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
from src.adaptive import (Adapter, Hysteresis, LossEstimator, RttEstimator,  # noqa: E402
                          attempt_limited, round_condition)
from src.model import analytic  # noqa: E402
from src.plotting import ALGORITHM_COLOR, INK, MUTED, WIDTH, plt, save  # noqa: E402
from src.selector import Condition  # noqa: E402

SETTINGS = selector.load_settings()
DEV = device.load().without(SETTINGS.exclude)
CFG = yaml.safe_load((ROOT / "configs" / "adaptive.yaml").read_text())
SCENARIO = next(s for s in SETTINGS.scenarios if s.name == CFG["scenario"])
NONE, FULL = Hysteresis(), Hysteresis(**CFG["hysteresis"])

# politika -> (güvenlik tabanı, histerezis[, enerji sınırı katı]) ya da sabit (algoritma, B)
POLICIES = {
    "savunmasız (taban 1)": (1, NONE),
    "histerezis (taban 1)": (1, FULL),
    "taban 2": (2, NONE),
    "taban 2 + histerezis": (2, FULL),
    "sabit ML-DSA-44 B=10": ("ML-DSA-44", 10),
    "sabit Falcon B=5": ("Falcon-padded-512", 5),
}
CAP_FLOORS = {1: "histerezis (taban 1)", 2: "taban 2 + histerezis"}   # sınırın eklendiği politikalar
for _floor, _name in CAP_FLOORS.items():
    for _k in CFG["energy_cap_multiples"]:
        POLICIES[f"{_name}, sınır {_k}x"] = (_floor, FULL, _k)


@cache
def options(loss_pct: float, delay_ms: float):
    return selector.candidates(DEV, SCENARIO, Condition(loss_pct, delay_ms, CFG["fragment_bytes"]),
                               SETTINGS)


_limited = attempt_limited(DEV, SCENARIO, SETTINGS, CFG["fragment_bytes"])


@cache
def _limited_cached(algorithm: str, impl_name: str, batch: int, loss_pct: float, delay_ms: float,
                    k: int):
    # Uygulama adı tek başına yetmez: ML-DSA-44 ve ML-DSA-65'in ikisinde de "m4fstack" var.
    c = next(c for c in options(loss_pct, delay_ms)
             if (c.impl.algorithm, c.impl.name, c.batch) == (algorithm, impl_name, batch))
    return _limited(c, loss_pct, delay_ms, k)


def limited(c, loss_pct: float, delay_ms: float, k: int):
    """attempt_limited'in önbellekli hâli (evaluate koşulu zaten yuvarladığı için tekrarlar çok)."""
    return _limited_cached(c.impl.algorithm, c.impl.name, c.batch, loss_pct, delay_ms, k)


def configure(cfg: dict) -> None:
    """Benzetimi başka ayarlarla kurar (adaptive.yaml biçiminde bir sözlük). Downgrade deneyi, ağ
    üzerindeki koşuları demo ayarlarıyla yapılan ağsız benzetimle karşılaştırmak için kullanır."""
    global CFG, SCENARIO, _limited
    CFG = cfg
    SCENARIO = next(s for s in SETTINGS.scenarios if s.name == cfg["scenario"])
    _limited = attempt_limited(DEV, SCENARIO, SETTINGS, cfg["fragment_bytes"])
    options.cache_clear()
    _limited_cached.cache_clear()


def nominal_energy_uj(floor: int) -> float:
    """Saldırısız koşuldaki (temel kayıp, D) optimum: okuma başına enerji, µJ."""
    best = selector.select(evaluate(CFG["base_loss_pct"], CFG["delay_ms"]), SETTINGS, floor, CFG["ram_kb"])
    return best.objective("enerji")


def evaluate(loss_pct: float, delay_ms: float):
    """Yuvarlanmış koşulun adayları. Sensör de aynısını yapar: yuvarlanmış tahmin değişmedikçe
    seçimi yeniden hesaplamaz (simulate'teki 'recomputations' sayacı)."""
    return options(*round_condition(loss_pct, delay_ms))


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
        cap = nominal_energy_uj(policy[0]) * policy[2] if len(policy) > 2 else None
        chooser = Adapter(evaluate, SETTINGS, policy[0], CFG["ram_kb"], policy[1], cap, limited)
    else:
        impl = DEV.default(policy[0])
        fixed = next(c for c in evaluate(0, CFG["delay_ms"]) if (c.impl, c.batch) == (impl, policy[1]))
    loss, rtt = LossEstimator(CFG["estimator"]["window_attempts"]), RttEstimator(CFG["estimator"]["rtt_gain"])
    waiting, log = [], []           # waiting: sonucu henüz bilinmeyen mesajlar
    recomputations, last_key = 0, None   # seçimin yeniden hesaplandığı karar sayısı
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
            seen = (0.0 if estimate is None else estimate,
                    CFG["delay_ms"] if rtt.delay is None else rtt.delay)
            recomputations += round_condition(*seen) != last_key
            last_key = round_condition(*seen)
            c = chooser.decide(*seen)
        else:
            c = fixed
        max_attempts = (chooser.max_attempts if adaptive else None) or SETTINGS.link["max_attempts"]
        net, _, _ = selector.model_inputs(c.impl, c.batch, SCENARIO, Condition(
            0, CFG["delay_ms"], CFG["fragment_bytes"]), SETTINGS)
        size = c.batch * net.reading_bytes + c.impl.signature_bytes
        n = math.ceil(size / net.fragment_bytes)
        success_ms = analytic.attempt_ms(net, n, size, c.impl.gateway_verify_ms)

        ready = batch_start + c.batch * SCENARIO.interval_ms       # son okuma üretildi
        time, attempts, delivered = max(ready, free) + c.impl.sign_ms, 0, False
        while attempts < max_attempts and not delivered:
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
                    "delivered": delivered,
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
            "lost_pct": 100 * sum(m["batch"] for m in during if not m["delivered"]) / readings,
            "category1_pct": 100 * sum(m["batch"] for m in during if m["category"] < 2) / readings,
            "changes": sum(a != b for a, b in zip(keys, keys[1:])),
            "decisions": len(log), "recomputations": recomputations,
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


ATTACK_STYLE = {"surekli": ("#257de0", "o"), "darbeli": ("#f47230", "s"), "hedefli": ("#00b894", "^")}


def cap_rows(rows: list[dict]) -> list[dict]:
    """Enerji sınırı ödünleşimi: her (taban, sınır, saldırı) için saldırı altındaki enerji artışı
    (aynı politikanın saldırısız enerjisine oranı) ve kaybolan okuma oranı. Sınırsız = 'yok'."""
    by = {(r["attack"], r["policy"]): r for r in rows}
    out = []
    for floor, base in CAP_FLOORS.items():
        for k in [None, *CFG["energy_cap_multiples"]]:
            policy = base if k is None else f"{base}, sınır {k}x"
            calm = by[("yok", policy)]["energy_mj"]
            for attack in CFG["attacks"]:
                r = by[(attack, policy)]
                out.append({"floor": floor, "cap_multiple": "yok" if k is None else k,
                            "cap_mj": "" if k is None else round(nominal_energy_uj(floor) * k / 1000, 3),
                            "attack": attack, "energy_mj": r["energy_mj"],
                            "energy_increase": round(r["energy_mj"] / calm, 2),
                            "lost_pct": r["lost_pct"], "late_pct": r["late_pct"]})
    return out


def draw_cap(rows: list[dict], path: Path, t: dict) -> None:
    """Ödünleşim eğrisi: x = saldırı altında enerji artışı, y = kaybolan okuma. Noktalar sınır sırasıyla
    birleştirilir; her eğrinin uçları ve sınırsız nokta etiketlenir."""
    fig, axes = plt.subplots(1, len(CAP_FLOORS), figsize=(WIDTH, 2.6), sharex=True, sharey=True,
                             layout="constrained")
    for ax, floor in zip(axes, CAP_FLOORS):
        for attack, (color, marker) in ATTACK_STYLE.items():
            pts = [r for r in rows if r["floor"] == floor and r["attack"] == attack]
            pts = pts[1:] + pts[:1]                      # 2x, 5x, 10x, sınırsız
            x = [r["energy_increase"] for r in pts]
            y = [r["lost_pct"] for r in pts]
            ax.plot(x, y, color=color, lw=1.5, marker=marker, ms=5, mec="white", mew=0.8,
                    label=t[attack])
            # Aynı yere düşen noktaların etiketleri birleştirilir ("5× = 10×")
            groups: list[list[dict]] = []
            for r in pts:
                last = groups[-1][-1] if groups else None
                if last and abs(r["energy_increase"] / last["energy_increase"] - 1) < 0.04 \
                        and abs(r["lost_pct"] - last["lost_pct"]) < 0.6:
                    groups[-1].append(r)
                else:
                    groups.append([r])
            if floor == 1:
                continue        # taban 1'de sınır neredeyse etkisiz; noktalar üst üste (bkz. not)
            previous = None
            for group in groups:
                text = " = ".join(t["none"] if r["cap_multiple"] == "yok" else f"{r['cap_multiple']}×"
                                  for r in group)
                x0 = group[0]["energy_increase"]
                # bir öncekine çok yakınsa etiket noktanın altına yazılır
                below = previous is not None and x0 / previous < 1.15
                ax.annotate(text, (x0, group[0]["lost_pct"]), xytext=(3, -9 if below else 4),
                            textcoords="offset points", fontsize=6.5, color=MUTED)
                previous = x0
        if floor == 1:
            ax.text(0.97, 0.95, t["inactive"], transform=ax.transAxes, ha="right", va="top",
                    fontsize=7, color=MUTED, linespacing=1.4)
        ax.set_xscale("log")
        ax.set_xlim(1.5, 16)
        ax.set_xticks([2, 3, 5, 10], ["2×", "3×", "5×", "10×"])
        ax.set_xticks([], minor=True)
        ax.set_title(t["floor"].format(floor), color=INK)
        ax.set_xlabel(t["x"])
    axes[0].set_ylabel(t["y"])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper center", ncols=3, frameon=False)
    save(fig, path)


CAP_TEXT = {"tr": {"surekli": "sürekli kayıp", "darbeli": "darbeli kayıp", "hedefli": "hedefli düşürme",
                   "none": "sınırsız", "floor": "Taban {}",
                   "inactive": "Sınır (2×, 5×, 10×) neredeyse etkisiz:\nsaldırı altında da uygun seçenek\n"
                               "(Falcon) var, yedek kural çalışmıyor",
                   "x": "Saldırı altında okuma başına enerji (saldırısız = 1)",
                   "y": "Kaybolan okuma (%)"},
            "en": {"surekli": "continuous loss", "darbeli": "pulsed loss", "hedefli": "targeted drop",
                   "none": "no cap", "floor": "Floor {}",
                   "inactive": "Cap (2×, 5×, 10×) has almost no effect:\na feasible option (Falcon)\n"
                               "remains under attack, no fallback",
                   "x": "Energy per reading under attack (no attack = 1)",
                   "y": "Lost readings (%)"}}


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
    caps = cap_rows(rows)
    experiment.write_csv(ROOT / "results" / "adaptive_energy_cap.csv", caps)
    for lang, t in TEXT.items():
        folder = ROOT / "results" / "figures" / ("" if lang == "tr" else lang)
        draw(shown, folder / "adaptive_timeline.pdf", t)
        draw_cap(caps, folder / "adaptive_energy_cap.pdf", CAP_TEXT[lang])
    print(f"{'saldırı':<10}{'politika':<40}{'enerji mJ':>10}{'geç/kayıp %':>13}{'kategori 1 %':>14}"
          f"{'kayıp oku. %':>13}{'değişim':>9}{'toparlanma s':>14}   (saldırı penceresi)")
    for r in rows:
        print(f"{r['attack']:<10}{r['policy']:<40}{r['energy_mj']:>10.2f}{r['late_pct']:>13.2f}"
              f"{r['category1_pct']:>14.1f}{r['lost_pct']:>13.2f}{r['changes']:>9.1f}{r['recovery_s']:>14.0f}")


if __name__ == "__main__":
    main()
