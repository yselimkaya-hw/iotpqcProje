#!/usr/bin/env python3
"""Değişken (Falcon-512) ve sabit uzunluklu (Falcon-padded-512) imzayı modelle karşılaştırır.

Kullanım (sudo gerekmez): .venv/bin/python scripts/compare_falcon.py [--lang en]
Çıktılar:
    results/falcon_variants.csv          her (f, B, kayıp) için parça, başarı ve enerji
    results/falcon_comparison.csv        (f, B) başına özet tablo
    results/figures/falcon_variants.pdf  ek şekil: yalnızca parça sayısı farklı olan (f, B) çiftleri

Enerji ve başarı okuma aralığına ve gecikmeye bağlı değildir; yalnızca B, f ve kayıp gezilir.
"""

import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import device, experiment, selector  # noqa: E402
from src.model import analytic  # noqa: E402
from src.plotting import INK, WIDTH, plt, save  # noqa: E402

TEXT = {"tr": {"loss": "Tek yön kayıp oranı p (%)", "energy": "Enerji farkı (%)",
               "success": "Başarı farkı (puan)", "a": "(a) Enerji: sabit - değişken",
               "b": "(b) Başarı: sabit - değişken"},
        "en": {"loss": "One-way loss rate p (%)", "energy": "Energy difference (%)",
               "success": "Success difference (points)", "a": "(a) Energy: fixed - variable",
               "b": "(b) Success: fixed - variable"}}
STYLE = [("#257de0", "o"), ("#f47230", "s"), ("#00b894", "^")]   # renk + işaretçi şekli


def rows() -> list[dict]:
    dev, settings = device.load(), selector.load_settings()
    d, k = settings.link["reading_bytes"], settings.link["max_attempts"]
    variable, padded = dev.default("Falcon-512"), dev.default("Falcon-padded-512")

    def evaluate(impl, batch, p, f):
        """(ortalama parça, başarı, okuma başına enerji); parça sayısına göre ağırlıklı."""
        n_mean = success = energy = 0.0
        for size, weight in impl.signature_sizes or ((impl.signature_bytes, 1.0),):
            n = analytic.fragments(batch, d, size, f)
            q = analytic.attempt_success(n, p)
            ok = analytic.delivery_success(q, k)
            radio, sign = dev.energy_uj(impl, batch * d + size, n,
                                        analytic.expected_attempts(q, k), ok)
            n_mean, success = n_mean + weight * n, success + weight * ok
            energy += weight * (radio + sign) / batch
        return n_mean, success, energy

    out = []
    for f in sorted({c.fragment_bytes for c in settings.conditions}):
        for batch in settings.batches:
            for loss in sorted({c.loss_pct for c in settings.conditions}):
                nv, sv, ev = evaluate(variable, batch, loss / 100, f)
                np_, sp, ep = evaluate(padded, batch, loss / 100, f)
                out.append({"fragment_bytes": f, "batch": batch, "loss_pct": loss,
                            "n_variable": round(nv, 4), "n_padded": np_,
                            "success_variable": round(sv, 5), "success_padded": round(sp, 5),
                            "energy_variable_uj": round(ev, 1), "energy_padded_uj": round(ep, 1),
                            "energy_change_pct": round(100 * (ep / ev - 1), 2)})
    return out


def summarize(table: list[dict]) -> list[dict]:
    """(f, B) başına özet; kayıpsız koşul ortalamaya katılmaz."""
    out = []
    for f, batch in dict.fromkeys((r["fragment_bytes"], r["batch"]) for r in table):
        g = [r for r in table if (r["fragment_bytes"], r["batch"]) == (f, batch) and r["loss_pct"]]
        change = [r["energy_change_pct"] for r in g]
        out.append({"fragment_bytes": f, "batch": batch, "n_variable_mean": g[0]["n_variable"],
                    "n_padded": g[0]["n_padded"],
                    "energy_change_mean_pct": round(statistics.fmean(change), 2),
                    "energy_change_max_pct": max(change),
                    "success_change_worst_points": round(min(
                        100 * (r["success_padded"] - r["success_variable"]) for r in g), 2)})
    return out


def draw(table: list[dict], summary: list[dict], path: Path, t: dict) -> None:
    """Yalnızca iki türün parça sayısı farklı olabilen çiftler; diğerlerinde fark sıfıra yakındır."""
    pairs = [(s["fragment_bytes"], s["batch"]) for s in summary
             if abs(s["n_padded"] - s["n_variable_mean"]) > 0.01]
    fig, axes = plt.subplots(1, 2, figsize=(WIDTH, 2.5), layout="constrained")
    for (f, batch), (color, marker) in zip(pairs, STYLE, strict=True):
        g = [r for r in table if (r["fragment_bytes"], r["batch"]) == (f, batch)]
        losses = [r["loss_pct"] for r in g]
        for ax, values in [(axes[0], [r["energy_change_pct"] for r in g]),
                           (axes[1], [100 * (r["success_padded"] - r["success_variable"]) for r in g])]:
            ax.plot(losses, values, color=color, marker=marker, ms=4, lw=1.2, mec="white", mew=0.4,
                    label=f"f = {f}, B = {batch}")
    for ax, title, ylabel in zip(axes, (t["a"], t["b"]), (t["energy"], t["success"])):
        ax.axhline(0, color=INK, lw=0.7)
        ax.set(title=title, xlabel=t["loss"], ylabel=ylabel)
    axes[0].legend(frameon=False)
    save(fig, path)


def main() -> None:
    parser = argparse.ArgumentParser(description="İki Falcon türünü karşılaştırır")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "falcon_variants.csv")
    parser.add_argument("--lang", choices=list(TEXT), default="tr", help="grafiğin dili")
    args = parser.parse_args()
    table = rows()
    summary = summarize(table)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.out, table)
    experiment.write_csv(args.out.with_name("falcon_comparison.csv"), summary)
    figures = args.out.parent / "figures" / ("" if args.lang == "tr" else args.lang)
    draw(table, summary, figures / "falcon_variants.pdf", TEXT[args.lang])
    print("Sabit uzunluğun (666 byte) değişkene göre farkı; kayıp %1-20 ortalaması ve en kötüsü")
    print(f"{'f':>4}{'B':>4}{'n değişken':>12}{'n sabit':>9}{'enerji % ort.':>15}{'en çok':>8}"
          f"{'başarı farkı (puan) en çok':>28}")
    for r in summary:
        print(f"{r['fragment_bytes']:>4}{r['batch']:>4}{r['n_variable_mean']:>12.2f}{r['n_padded']:>9}"
              f"{r['energy_change_mean_pct']:>15.2f}{r['energy_change_max_pct']:>8.2f}"
              f"{r['success_change_worst_points']:>28.2f}")


if __name__ == "__main__":
    main()
