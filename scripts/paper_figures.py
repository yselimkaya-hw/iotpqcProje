#!/usr/bin/env python3
"""Makale şekillerini results/figures/paper/tr ve paper/en altında toplar (sudo gerekmez).

Kullanım: .venv/bin/python scripts/paper_figures.py

Enerji karşılaştırmasını burada çizer. Diğer şekilleri kendi scriptlerinin çıktısından kopyalar;
önce select_report, analyze_model, analyze_queue (grid ve runs_long), analyze_repeats ve compare_falcon
hem tr hem en için çalıştırılmış olmalıdır.

Türkçe şekillerin 300 dpi PNG kopyaları results/figures/paper/png/ altında toplanır (Word raporu için).
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from src import device, experiment, selector  # noqa: E402
from src.plotting import ALGORITHM_COLOR, INK, MUTED, WIDTH, plt, save  # noqa: E402
from src.selector import Condition  # noqa: E402

FIGURES = ROOT / "results" / "figures"
COPIES = {"fig1_crossover_map": "crossover_map", "fig2a_validation_success": "success_rate",
          "fig2b_validation_latency": "latency_scatter", "fig2c_validation_queue": "queue_runs_long",
          "fig2d_validation_stability": "queue_grid",
          "fig3_stability": "stability_endustriyel", "fig5_repeat_distribution": "repeat_outlier",
          "figS1_falcon_variants": "falcon_variants", "figS2_crossover_all": "crossover_all",
          "fig7_energy_cap": "adaptive_energy_cap"}

# Enerji şeklinin koşulu: endüstriyel senaryo, taban 1, 64 KB (geçiş haritasıyla aynı)
SCENARIO, DELAY, FRAGMENT, FLOOR, RAM_KB, BAR_LOSS = "endustriyel", 50, 98, 1, 64, 2
LOSSES = np.arange(0, 12.01, 0.125)
MARKERS = {"Falcon-padded-512": "o", "ML-DSA-44": "s", "ML-DSA-65": "^"}

TEXT = {"tr": {"loss": "Tek yön kayıp oranı p (%)", "energy": "Okuma başına enerji (mJ)",
               "a": "(a) En ucuz uygulanabilir B ile", "b": f"(b) p = %{BAR_LOSS}, B'ye göre dağılım",
               "radio": "radyo", "sign": "imzalama", "no": "× uygulanabilir değil",
               "change": "B değişimi"},
        "en": {"loss": "One-way loss rate p (%)", "energy": "Energy per reading (mJ)",
               "a": "(a) With the cheapest feasible B", "b": f"(b) p = {BAR_LOSS}%, breakdown by B",
               "radio": "radio", "sign": "signing", "no": "× infeasible", "change": "B changes"}}


def energy_table(dev, settings) -> list[dict]:
    """Her kayıp ve algoritma için en ucuz uygulanabilir aday; yoksa satır yoktur."""
    scenario = next(s for s in settings.scenarios if s.name == SCENARIO)
    rows = []
    for p in LOSSES:
        options = selector.candidates(dev, scenario, Condition(float(p), DELAY, FRAGMENT), settings)
        for alg in MARKERS:
            best = selector.select([c for c in options if c.impl.algorithm == alg], settings, FLOOR,
                                   RAM_KB)
            if best:
                rows.append({"loss_pct": float(p), "algorithm": alg,
                             "implementation": best.impl.name, "batch": best.batch,
                             "radio_mj": round(best.radio_uj / 1000, 4),
                             "sign_mj": round(best.sign_uj / 1000, 4),
                             "energy_mj": round((best.radio_uj + best.sign_uj) / 1000, 4)})
    return rows


def breakdown_table(dev, settings) -> list[dict]:
    """BAR_LOSS'ta algoritma x B; her algoritma için bütçeye sığan en ucuz uygulama."""
    scenario = next(s for s in settings.scenarios if s.name == SCENARIO)
    options = selector.candidates(dev, scenario, Condition(BAR_LOSS, DELAY, FRAGMENT), settings)
    rows = []
    for alg in [*MARKERS, "SLH-DSA-SHA2-128s"]:
        for batch in settings.batches:
            fits = [c for c in options if (c.impl.algorithm, c.batch) == (alg, batch)
                    and "RAM" not in c.violations(settings, FLOOR, RAM_KB)]
            c = min(fits, key=lambda c: c.objective("enerji"))
            rows.append({"algorithm": alg, "implementation": c.impl.name, "batch": batch,
                         "radio_mj": round(c.radio_uj / 1000, 4),
                         "sign_mj": round(c.sign_uj / 1000, 4),
                         "violations": " ve ".join(c.violations(settings, FLOOR, RAM_KB))})
    return rows


def draw_energy(lines: list[dict], bars: list[dict], path: Path, t: dict) -> None:
    fig, (left, right) = plt.subplots(1, 2, figsize=(WIDTH, 3.0), layout="constrained")
    for i, (alg, marker) in enumerate(MARKERS.items()):
        color = ALGORITHM_COLOR[alg]
        mine = [r for r in lines if r["algorithm"] == alg]
        x, y = [r["loss_pct"] for r in mine], [r["energy_mj"] for r in mine]
        # İşaretçi: çizginin başı ve B'nin değiştiği yerler; çizgi orada kesilir
        starts = [j for j in range(len(mine)) if j == 0 or mine[j]["batch"] != mine[j - 1]["batch"]]
        for first, end in zip(starts, starts[1:] + [len(mine)]):
            left.plot(x[first:end], y[first:end], color=color, lw=1.4)
        left.plot([x[j] for j in starts], [y[j] for j in starts], marker, color=color, ms=4.5,
                  mec="white", mew=0.5)
        for j in starts:
            left.annotate(f"{mine[j]['batch']}", (x[j], y[j]), xytext=(3, -9 if i < 2 and j == 0 else 4),
                          textcoords="offset points", fontsize=6.5, color=INK)
        for k, r in enumerate(r for r in bars if r["algorithm"] == alg):
            place = k + (i - 1) * 0.27
            right.bar(place, r["sign_mj"], 0.24, color=color, edgecolor="white", lw=0.4)
            right.bar(place, r["radio_mj"], 0.24, bottom=r["sign_mj"], color=color, alpha=0.4,
                      edgecolor="white", lw=0.4)
            if r["violations"]:
                right.annotate("×", (place, r["sign_mj"] + r["radio_mj"]), xytext=(0, 1),
                               textcoords="offset points", ha="center", fontsize=8, color=INK)
    batches = list(dict.fromkeys(r["batch"] for r in bars))
    left.set(title=t["a"], xlabel=t["loss"], ylabel=t["energy"], ylim=(0, None), xlim=(-0.3, 12))
    right.set(title=t["b"], xlabel="B", ylabel=t["energy"], xticks=range(len(batches)),
              xticklabels=batches)
    right.grid(axis="x", visible=False)
    right.legend(handles=[Patch(color=MUTED, alpha=0.4, label=t["radio"]),
                          Patch(color=MUTED, label=t["sign"]),
                          Line2D([], [], lw=0, label=t["no"])], frameon=False)
    fig.legend(handles=[Line2D([], [], color=ALGORITHM_COLOR[a], marker=m, ms=4.5, lw=1.4, label=a)
                        for a, m in MARKERS.items()], loc="outside upper center", ncols=3,
               frameon=False)
    save(fig, path)


def main() -> None:
    settings = selector.load_settings()
    dev = device.load().without(settings.exclude)
    lines, bars = energy_table(dev, settings), breakdown_table(dev, settings)
    experiment.write_csv(ROOT / "results" / "energy_comparison.csv", lines)
    experiment.write_csv(ROOT / "results" / "energy_breakdown.csv", bars)
    for lang in TEXT:
        source, target = FIGURES / ("" if lang == "tr" else lang), FIGURES / "paper" / lang
        target.mkdir(parents=True, exist_ok=True)
        draw_energy(lines, bars, target / "fig4_energy.pdf", TEXT[lang])
        for name, original in COPIES.items():
            shutil.copyfile(source / f"{original}.pdf", target / f"{name}.pdf")
            if (source / f"{original}.png").exists():        # PNG'ler yalnızca Word raporu (tr) için
                shutil.copyfile(source / f"{original}.png", target / f"{name}.png")
        print(f"{target}: {len(list(target.glob('*.pdf')))} şekil")
    # Word raporunun kullandığı PNG'ler: Türkçe şekillerin hepsi (fig6, train_tree'den gelir)
    png = FIGURES / "paper" / "png"
    png.mkdir(exist_ok=True)
    for path in (FIGURES / "paper" / "tr").glob("*.png"):
        shutil.copyfile(path, png / path.name)
    print(f"{png}: {len(list(png.glob('*.png')))} PNG")


if __name__ == "__main__":
    main()
