#!/usr/bin/env python3
"""Seçici raporu: her güvenlik tabanı için seçimler, çözümsüz koşullar ve geçiş haritaları.

Kullanım (sudo gerekmez): .venv/bin/python scripts/select_report.py [--lang en]
Duyarlılık: --min-success 0.995 (güvenlik payı), --exclude Falcon-padded-512 (değişken uzunluklu
Falcon ile); bu durumda ana sonuçların üzerine yazmamak için --results ile başka bir klasör verin.

Çıktılar:
    results/selection.csv             her koşul, taban, RAM bütçesi ve hedef için seçim
    results/no_option.csv             uygun seçenek olmayan koşullar ve eleyen kısıtlar
    results/figures/crossover_map.pdf ana şekil: ML-DSA-44 <-> Falcon geçişi
    results/figures/crossover_all.pdf aynı harita, bütün senaryo ve gecikmeler
    results/figures/stability_*.pdf   algoritma x kayıp için kararlı ve uygulanabilir B aralığı
"""

import argparse
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from src import device, experiment, selector  # noqa: E402
from src.plotting import ALGORITHM_COLOR, INK, MUTED, NONE_COLOR, WIDTH, plt, save  # noqa: E402
from src.selector import Condition  # noqa: E402

OBJECTIVES = ["enerji", "enerji+dinleme", "byte", "gecikme"]
SCALES = np.logspace(-1, 1, 81)        # E_byte/E_cycle: nominalin 0,1 - 10 katı
MAP_LOSSES = np.arange(0, 12.01, 0.125)   # bunun üstünde zaten uygun seçenek yok
# Haritadaki sayılar; 0 = uygun seçenek yok
CODES = {"Falcon-512": 1, "Falcon-padded-512": 2, "ML-DSA-44": 3, "ML-DSA-65": 4,
         "SLH-DSA-SHA2-128s": 5}
FALCON = [CODES["Falcon-512"], CODES["Falcon-padded-512"]]
MAP_FLOOR, MAP_RAM_KB = 1, 64          # Falcon'un aday olabildiği taban ve bütçe

TEXT = {
    "tr": {"loss": "Tek yön kayıp oranı p (%)", "ratio": "$E_{byte}/E_{cycle}$ (cycle/byte)",
           "nominal": "nominal cihaz", "none": "uygun seçenek yok",
           "limit": "ML-DSA-44'ün uygulanabilirlik sınırı",
           "feasible": "uygulanabilir B aralığı", "stable": "kararlı, ama başarı/deadline yetersiz",
           "unstable": "kararlı B yok", "algorithm": "Algoritma",
           "scenario": {"stres": "Stres", "endustriyel": "Endüstriyel", "yavas": "Yavaş izleme",
                        "cevre": "Çevre izleme"}},
    "en": {"loss": "One-way loss rate p (%)", "ratio": "$E_{byte}/E_{cycle}$ (cycles/byte)",
           "nominal": "nominal device", "none": "no feasible option",
           "limit": "ML-DSA-44 feasibility limit",
           "feasible": "feasible B range", "stable": "stable, but success/deadline not met",
           "unstable": "no stable B", "algorithm": "Algorithm",
           "scenario": {"stres": "Stress", "endustriyel": "Industrial", "yavas": "Slow monitoring",
                        "cevre": "Environmental"}},
}


def seconds(ms: float) -> str:
    return f"{ms / 1000:g} s"


# --- tablolar ---

def build_tables(dev, settings) -> tuple[list[dict], list[dict], dict]:
    selections, empty, options = [], [], {}
    for sc in settings.scenarios:
        for cond in settings.conditions:
            opts = options[sc.name, cond] = selector.candidates(dev, sc, cond, settings)
            for floor in settings.floors:
                for ram in settings.ram_budgets_kb:
                    where = {"scenario": sc.name, "interval_ms": sc.interval_ms,
                             "deadline_ms": sc.deadline_ms, "loss_pct": cond.loss_pct,
                             "delay_ms": cond.delay_ms, "fragment_bytes": cond.fragment_bytes,
                             "nist_floor": floor, "ram_kb": ram}
                    for objective in OBJECTIVES:
                        c = selector.select(opts, settings, floor, ram, objective)
                        selections.append({**where, "objective": objective, **({
                            "algorithm": c.impl.algorithm, "implementation": c.impl.name,
                            "batch": c.batch, "energy_uj": round(c.radio_uj + c.sign_uj, 1),
                            "radio_uj": round(c.radio_uj, 1), "sign_uj": round(c.sign_uj, 1),
                            "radio_bytes": round(c.radio_bytes, 1),
                            "latency_ms": round(c.latency_ms, 1), "rho": round(c.rho, 3),
                            "on_time": round(c.on_time, 4)} if c else dict.fromkeys(
                                ["algorithm", "implementation", "batch", "energy_uj", "radio_uj",
                                 "sign_uj", "radio_bytes", "latency_ms", "rho", "on_time"], ""))})
                    if selector.select(opts, settings, floor, ram) is None:
                        alone, counts = selector.explain_empty(opts, settings, floor, ram)
                        empty.append({**where, "single_relaxation": " ya da ".join(alone) or "yok",
                                      "candidates": len(opts),
                                      **{f"eliminated_{k}": v for k, v in counts.items()}})
    return selections, empty, options


def print_selection(selections: list[dict], settings) -> None:
    total = len(settings.conditions)
    for objective in OBJECTIVES:
        print(f"\n### Hedef: {objective}   (her hücre {total} ağ koşulu; '-' = uygun seçenek yok)")
        print(f"{'taban':>5}{'RAM KB':>8}  " + "".join(f"{s.name:<34}" for s in settings.scenarios))
        for floor in settings.floors:
            for ram in settings.ram_budgets_kb:
                cells = []
                for sc in settings.scenarios:
                    count = Counter(r["algorithm"] or "-" for r in selections
                                    if (r["objective"], r["nist_floor"], r["ram_kb"], r["scenario"])
                                    == (objective, floor, ram, sc.name))
                    cells.append(", ".join(f"{k} {v}" for k, v in count.most_common()))
                print(f"{floor:>5}{ram:>8}  " + "".join(f"{c:<34}" for c in cells))

    print("\n### Algoritma seçimi koşula göre değişiyor mu? (hedef: enerji)")
    for floor in settings.floors:
        for ram in settings.ram_budgets_kb:
            rows = [r for r in selections if r["objective"] == "enerji" and r["algorithm"]
                    and (r["nist_floor"], r["ram_kb"]) == (floor, ram)]
            algorithms = Counter(r["algorithm"] for r in rows)
            batches = Counter(r["batch"] for r in rows)
            verdict = "DEĞİŞİYOR" if len(algorithms) > 1 else "HEP AYNI "
            print(f"taban {floor}, {ram:>3} KB: {verdict} {dict(algorithms)}; "
                  f"B dağılımı {dict(sorted(batches.items()))}")


def print_empty(empty: list[dict], settings) -> None:
    print("\n### Uygun seçenek olmayan koşullar")
    print("'tek başına açan': yalnızca o kısıt kaldırılsa en az bir seçenek kalır; 'yok': birden "
          "fazla kısıt birlikte engelliyor")
    for floor in settings.floors:
        for ram in settings.ram_budgets_kb:
            print(f"\ntaban {floor}, RAM {ram} KB")
            for sc in settings.scenarios:
                rows = [r for r in empty if (r["nist_floor"], r["ram_kb"], r["scenario"])
                        == (floor, ram, sc.name)]
                losses = dict(sorted(Counter(r["loss_pct"] for r in rows).items()))
                reasons = dict(Counter(r["single_relaxation"] for r in rows).most_common())
                print(f"  {sc.name:<12}{len(rows):>3}/{len(settings.conditions)}  "
                      f"kayıp %: koşul sayısı {losses}\n{'':<14}tek başına açan: {reasons}")


# --- geçiş haritası ---

def crossover(dev, settings, sc, delay, fragment) -> tuple[np.ndarray, list[int]]:
    """Seçilen algoritma haritası (satır: oran, sütun: kayıp) ve her kayıpta ML-DSA-44'ün
    uygulanabilir en büyük B'si (0: uygulanabilir değil).

    Oran yalnızca hedefi değiştirir, kısıtları değiştirmez: adaylar her kayıp için bir kez
    değerlendirilir.
    """
    grid_map, batches = np.zeros((len(SCALES), len(MAP_LOSSES))), []
    for j, p in enumerate(MAP_LOSSES):
        opts = selector.candidates(dev, sc, Condition(float(p), delay, fragment), settings)
        feasible = [c for c in opts if not c.violations(settings, MAP_FLOOR, MAP_RAM_KB)]
        batches.append(max((c.batch for c in feasible if c.impl.algorithm == "ML-DSA-44"),
                           default=0))
        for i, scale in enumerate(SCALES):
            best = selector.select(feasible, settings, MAP_FLOOR, MAP_RAM_KB, "enerji", scale)
            grid_map[i, j] = CODES[best.impl.algorithm] if best else 0
    return grid_map, batches


def draw_crossover(dev, settings, path, t, scenarios, delays, fragment, height) -> dict:
    nominal = dev.tx_byte_uj / dev.cycle_uj
    colors = ListedColormap([NONE_COLOR] + [ALGORITHM_COLOR[a] for a in CODES])
    fig, axes = plt.subplots(len(scenarios), len(delays), sharex=True, sharey=True,
                             figsize=(WIDTH, height), layout="constrained", squeeze=False)
    maps, seen = {}, set()
    for i, sc in enumerate(scenarios):
        for j, delay in enumerate(delays):
            ax = axes[i][j]
            m, batches = crossover(dev, settings, sc, delay, fragment)
            maps[sc.name, delay] = (m, batches)
            limit = max((p for p, b in zip(MAP_LOSSES, batches) if b), default=-1)
            seen |= set(np.unique(m).astype(int))
            ax.pcolormesh(MAP_LOSSES, SCALES * nominal, m, cmap=colors, vmin=-0.5, vmax=len(CODES) + 0.5,
                          shading="nearest", edgecolors="face", linewidth=0.3)
            ax.axhline(nominal, color=INK, lw=0.9, ls="--")
            if limit >= 0:
                ax.axvline(limit + 0.0625, color=INK, lw=0.9, ls=":")
            ax.set_yscale("log")
            ax.set_xticks([0, 2, 4, 6, 8, 10, 12])
            ax.grid(False)
            if i == 0:
                ax.set_title(f"D = {delay} ms", color=INK)
            if j == len(delays) - 1:
                ax.annotate(f"{t['scenario'][sc.name]}\n$T_s$ = {seconds(sc.interval_ms)}",
                            (1.04, 0.5), xycoords="axes fraction", rotation=270, va="center",
                            ha="left", fontsize=7.5)
    fig.supxlabel(t["loss"], fontsize=8)
    fig.supylabel(t["ratio"], fontsize=8)
    names = {0: t["none"]} | {code: alg.replace("-SHA2", "") for alg, code in CODES.items()}
    handles = [Patch(facecolor=colors(k), label=names[k]) for k in (3, 1, 2, 4, 5, 0) if k in seen]
    handles += [plt.Line2D([], [], color=INK, lw=0.9, ls="--", label=t["nominal"]),
                plt.Line2D([], [], color=INK, lw=0.9, ls=":", label=t["limit"])]
    fig.legend(handles=handles, loc="outside upper center", ncols=len(handles), frameon=False,
               handlelength=1.8, columnspacing=1.2)
    save(fig, path)
    return maps


def print_crossover(maps: dict) -> None:
    """Nominal orandaki geçiş noktası ve geçişe neyin yol açtığı."""
    print(f"\n### ML-DSA-44 <-> Falcon geçişi (taban {MAP_FLOOR}, {MAP_RAM_KB} KB, nominal cihaz)")
    middle = len(SCALES) // 2
    for (name, delay), (m, batches) in maps.items():
        falcon = np.flatnonzero(np.isin(m[middle], FALCON))
        if not len(falcon):
            print(f"{name:<12} D={delay:>3}: Falcon hiç seçilmiyor")
            continue
        j = falcon[0]
        if batches[j] == 0:
            cause = "ML-DSA-44 artık uygulanabilir değil"
        elif j and batches[j] < batches[j - 1]:
            cause = f"kısıtlar ML-DSA-44'te B'yi küçültüyor ({batches[j - 1]} -> {batches[j]})"
        else:
            cause = "ML-DSA-44 uygulanabilir ama daha pahalı"
        back = " (arada ML-DSA-44'e geri dönüyor)" if np.any(m[middle][j:] == CODES["ML-DSA-44"]) else ""
        print(f"{name:<12} D={delay:>3}: Falcon %{MAP_LOSSES[j]:g} - %{MAP_LOSSES[falcon[-1]]:g} "
              f"kayıpta{back}; sebep: {cause}")


# --- kararlılık haritası ---

def batch_range(batches: list[int]) -> str:
    return f"{min(batches)}" if len(batches) == 1 else f"{min(batches)}–{max(batches)}"


def draw_stability(dev, settings, options, sc, fragment, path, t) -> None:
    """Hücre rengi durum, yazı B aralığı. Cihaz modelindeki varsayılan uygulamalarla."""
    algorithms = [a for a in CODES if any(i.algorithm == a for i in dev.implementations)]
    conds = [c for c in settings.conditions if c.fragment_bytes == fragment]
    delays = sorted({c.delay_ms for c in conds})
    losses = sorted({c.loss_pct for c in conds})
    colors = ListedColormap([NONE_COLOR, "#cce3fd", "#519ced"])
    fig, axes = plt.subplots(2, 2, sharex=True, sharey=True, figsize=(WIDTH, 4.2),
                             layout="constrained")
    for ax, delay in zip(axes.flat, delays):
        state = np.zeros((len(algorithms), len(losses)))
        for j, p in enumerate(losses):
            opts = options[sc.name, Condition(p, delay, fragment)]
            for i, alg in enumerate(algorithms):
                mine = [c for c in opts if c.impl.algorithm == alg and c.impl.default]
                stable = [c.batch for c in mine if c.rho < 1]
                # Yalnızca kararlılık, başarı ve deadline; güvenlik ve RAM burada uygulanmaz.
                feasible = [c.batch for c in mine if not c.violations(settings, 0, 10 ** 6)]
                state[i, j] = 2 if feasible else 1 if stable else 0
                ax.text(j, i, batch_range(feasible or stable) if stable else "–", ha="center",
                        va="center", fontsize=7, color=INK)
        ax.pcolormesh(range(len(losses)), range(len(algorithms)), state, cmap=colors, vmin=-0.5,
                      vmax=2.5, shading="nearest", edgecolor="white", linewidth=1)
        ax.set_xticks(range(len(losses)), [f"{p:g}" for p in losses])
        ax.set_yticks(range(len(algorithms)), [a.replace("-SHA2", "") for a in algorithms])
        ax.grid(False)
        ax.set_title(f"D = {delay} ms", color=INK)
    axes[0][0].invert_yaxis()   # sharey: bir kez çevirmek hepsini çevirir
    fig.supxlabel(t["loss"], fontsize=8)
    fig.legend(handles=[Patch(facecolor=colors(2), label=t["feasible"]),
                        Patch(facecolor=colors(1), label=t["stable"]),
                        Patch(facecolor=colors(0), label=t["unstable"])],
               loc="outside upper center", ncols=3, frameon=False)
    save(fig, path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seçici raporu ve haritalar")
    parser.add_argument("--lang", choices=list(TEXT), default="tr", help="grafiklerin dili")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--min-success", type=float, help="modelin başarı eşiği (güvenlik payı)")
    parser.add_argument("--exclude", nargs="+",
                        help="aday olmayacak algoritmalar (varsayılan: configs/scenarios.yaml)")
    args = parser.parse_args()
    dev, settings, t = device.load(), selector.load_settings(), TEXT[args.lang]
    if args.min_success:
        settings = replace(settings, min_success=args.min_success)
    excluded = settings.exclude if args.exclude is None else args.exclude
    dev = replace(dev, implementations=tuple(i for i in dev.implementations
                                             if i.algorithm not in excluded))
    figures = args.results / "figures" / ("" if args.lang == "tr" else args.lang)
    args.results.mkdir(parents=True, exist_ok=True)

    print("Cihaz değerleri GEÇİCİDİR (pqm4 ve datasheet); firmware/ ölçümleriyle değiştirilecek.")
    print(f"E_byte (gönderme) = {dev.tx_byte_uj:.2f} uJ, E_cycle = {1000 * dev.cycle_uj:.3f} nJ, "
          f"oran = {dev.tx_byte_uj / dev.cycle_uj:.0f} cycle/byte")
    selections, empty, options = build_tables(dev, settings)
    experiment.write_csv(args.results / "selection.csv", selections)
    if empty:
        experiment.write_csv(args.results / "no_option.csv", empty)
    print_selection(selections, settings)
    print_empty(empty, settings)

    delays = sorted({c.delay_ms for c in settings.conditions})
    fragment = max(c.fragment_bytes for c in settings.conditions)
    for sc in settings.scenarios:
        draw_stability(dev, settings, options, sc, fragment, figures / f"stability_{sc.name}.pdf", t)
    maps = draw_crossover(dev, settings, figures / "crossover_all.pdf", t, settings.scenarios,
                          delays, fragment, 6.4)
    industrial = [s for s in settings.scenarios if s.name == "endustriyel"]
    draw_crossover(dev, settings, figures / "crossover_map.pdf", t, industrial, delays, fragment, 2.4)
    print_crossover(maps)
    print(f"\nTablolar: {args.results}/selection.csv, no_option.csv\nGrafikler: {figures}")


if __name__ == "__main__":
    main()
