#!/usr/bin/env python3
"""Uç koşunun farklı seed'lerle tekrarını modelin dağılımıyla karşılaştırır (sudo gerekmez).

Kullanım:
    .venv/bin/python scripts/analyze_repeats.py --predict   # koşudan ÖNCE: seed başına öngörü
    .venv/bin/python scripts/analyze_repeats.py             # koşudan sonra: ölçüm ve model

Yük 1'e yakınken 300 mesajlık bir koşunun ortalama beklemesi koşudan koşuya çok değişir. Tek bir
ölçüm modelin ORTALAMASIYLA değil, aynı uzunluktaki koşuların DAĞILIMIYLA karşılaştırılmalıdır.

Çıktı: results/repeat_outlier.csv, results/figures/repeat_outlier.pdf
"""

import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src import experiment, grid, metrics, netem_prng  # noqa: E402
from src.model import analytic, queueing  # noqa: E402
from src.plotting import INK, WIDTH, plt, save  # noqa: E402

TEXT = {"tr": ("Koşunun ortalama bekleme süresi (ms)", "Kümülatif oran", "model (20.000 koşu)",
               "ölçüm (10 tekrar)", "ilk ölçüm (uç koşu)"),
        "en": ("Mean waiting time of a run (ms)", "Cumulative fraction", "model (20,000 runs)",
               "measured (10 repeats)", "first measurement (outlier)")}


def model_waits(cfg, runs: int = 20_000) -> np.ndarray:
    """Aynı uzunlukta koşuların ortalama beklemeleri, modelin servis dağılımından."""
    service = queueing.service(cfg, grid.costs(cfg))
    draws, _ = queueing.sample_services(service, (runs, cfg.messages), seed=7)
    return np.sort(queueing.lindley_waits(draws, cfg.reading_interval_ms * cfg.batch).mean(axis=1))


def predicted_waits(cfg, seeds) -> np.ndarray:
    """netem'in verilen seed'lerdeki GERÇEK kayıplarıyla hesaplanan ortalama beklemeler.

    Yalnızca sabit uzunluklu imzalar içindir (n her mesajda aynı).
    """
    costs = grid.costs(cfg)
    group, = analytic.size_groups(cfg, costs)
    attempts, delivered = netem_prng.replay([group.n] * cfg.messages, cfg.loss_pct, seeds,
                                            cfg.max_attempts)
    last = analytic.attempt_ms(cfg, group.n, group.message_bytes, costs.verify_ms)
    services = costs.sign_ms + (attempts - delivered) * cfg.wait_ms(group.n) + delivered * last
    return queueing.lindley_waits(services.T, cfg.reading_interval_ms * cfg.batch).mean(axis=1)


def ks_critical(n: int) -> float:
    """Kolmogorov-Smirnov %5 eşiği (tek örneklem, Stephens yaklaşımı)."""
    return 1.358 / (n ** 0.5 + 0.12 + 0.11 / n ** 0.5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tekrarları modelin dağılımıyla karşılaştırır")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "runs_repeat_outlier.yaml")
    parser.add_argument("--first", type=Path, help="ilk (uç) ölçümün klasörü",
                        default=ROOT / "data/raw_validate_1s/ML-DSA-44_B1_p2_D200_f98")
    parser.add_argument("--predict", action="store_true", help="ölçüm olmadan yalnızca öngörü")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--lang", choices=list(TEXT), default="tr")
    args = parser.parse_args()
    g = grid.load(args.grid)
    cfg = next(iter(g.configs.values()))
    model = model_waits(cfg)
    low, middle, high = np.quantile(model, [0.025, 0.5, 0.975])
    print(f"Model, {cfg.messages} mesajlık koşu: ortalama {model.mean():.0f}, medyan {middle:.0f} ms, "
          f"koşuların %95'i {low:.0f} - {high:.0f} ms arasında")
    predictions = dict(zip(g.configs, predicted_waits(cfg, [c.seed for c in g.configs.values()])))

    def percentile(value):
        return 100 * np.searchsorted(model, value) / len(model)

    if args.predict:
        random_seeds = predicted_waits(cfg, range(500))
        print(f"netem'in kendi kayıplarıyla 500 başka seed: ortalama {random_seeds.mean():.0f}, "
              f"medyan {np.median(random_seeds):.0f} ms")
        for name, value in predictions.items():
            print(f"  {name:<32} öngörü {value:>6.0f} ms  (model dağılımında %{percentile(value):.0f})")
        print(f"  öngörülerin ortalaması {statistics.fmean(predictions.values()):.0f} ms")
        return

    def mean_wait(folder):
        return statistics.fmean(float(m["queue_wait_ms"])
                                for m in experiment.read_csv(folder / "messages.csv"))

    rows = []
    for name, c in g.configs.items():
        folder = g.raw_dir / name
        if not folder.is_dir():
            sys.exit(f"HATA: {folder} yok; önce kampanyayı çalıştırın.")
        messages = experiment.read_csv(folder / "messages.csv")
        rho = statistics.fmean(metrics.service_ms(c, m) for m in messages) / c.reading_interval_ms
        wait = mean_wait(folder)
        rows.append({"name": name, "rho_measured": round(rho, 4), "wait_measured_ms": round(wait, 1),
                     "wait_netem_replay_ms": round(float(predictions[name]), 1),
                     "model_percentile": round(percentile(wait), 1)})
        print(f"  {name:<32} rho {rho:.3f}  ölçüm {wait:>6.0f}  netem hesabı {predictions[name]:>6.0f} ms"
              f"  (model dağılımında %{percentile(wait):.0f})")
    waits = np.sort([r["wait_measured_ms"] for r in rows])
    cdf = np.searchsorted(model, waits) / len(model)
    steps = np.arange(len(waits))
    ks = max(np.max((steps + 1) / len(waits) - cdf), np.max(cdf - steps / len(waits)))
    first = mean_wait(args.first)
    print(f"Ölçüm: ortalama {waits.mean():.0f}, medyan {np.median(waits):.0f} ms; "
          f"%95 aralığında {np.sum((waits >= low) & (waits <= high))}/{len(waits)}")
    print(f"KS = {ks:.3f}, %5 eşiği {ks_critical(len(waits)):.3f}: "
          f"{'model ile uyumlu' if ks < ks_critical(len(waits)) else 'model ile UYUMSUZ'}")
    # KS az örnekle zayıftır; ortalama ayrıca sınanır: modelden çekilen aynı sayıda koşunun
    # ortalaması ne sıklıkla ölçülen (ve seed'lerden öngörülen) ortalama kadar yüksek çıkıyor?
    means = np.random.default_rng(1).choice(model, (100_000, len(waits))).mean(axis=1)
    replay = statistics.fmean(predictions.values())
    print(f"Modelde {len(waits)} koşunun ortalaması ölçülen kadar yüksek: %{100 * np.mean(means >= waits.mean()):.1f}; "
          f"netem hesabı ({replay:.0f} ms) kadar yüksek: %{100 * np.mean(means >= replay):.1f}")
    print(f"İlk ölçüm {first:.0f} ms: model dağılımında %{percentile(first):.1f}")
    args.results.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.results / "repeat_outlier.csv", rows)

    x_label, y_label, model_label, measured_label, first_label = TEXT[args.lang]
    fig, ax = plt.subplots(figsize=(WIDTH / 2, 2.9), layout="constrained")
    ax.plot(model, np.linspace(0, 1, len(model)), color=INK, lw=1, label=model_label)
    ax.plot(waits, (steps + 0.5) / len(waits), "o", color="#257de0", ms=4, mec="white", mew=0.4,
            label=measured_label)
    ax.axvline(first, color="#f47230", lw=1, ls="--", label=first_label)
    ax.set(xscale="log", xlabel=x_label, ylabel=y_label, ylim=(0, 1))
    fig.legend(loc="outside upper center", frameon=False, fontsize=7)
    figures = args.results / "figures" / ("" if args.lang == "tr" else args.lang)
    save(fig, figures / "repeat_outlier.pdf")


if __name__ == "__main__":
    main()
