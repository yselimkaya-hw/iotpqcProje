#!/usr/bin/env python3
"""Kararlılık koşulunu ve kuyruk yaklaşımlarını ölçümle karşılaştırır (sudo gerekmez).

Kullanım:
    .venv/bin/python scripts/analyze_queue.py                                  # configs/grid.yaml
    .venv/bin/python scripts/analyze_queue.py --grid configs/runs_long.yaml
    .venv/bin/python scripts/analyze_queue.py --grid configs/runs_validate_1s.yaml \\
        --samples configs/runs_service_f98.yaml

--samples verilirse kuyruk, o ızgarada ÖLÇÜLEN servis sürelerinden Lindley ile de hesaplanır:
sensör servis süresi = ölçülen S - PC imzalama süresi + Cortex-M4 imzalama süresi.

Çıktılar: results/queue_<ızgara>.csv ve results/figures/queue_<ızgara>.pdf
"""

import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src import experiment, grid, metrics, stats  # noqa: E402
from src.model import analytic, queueing  # noqa: E402
from src.plotting import INK, WIDTH, plt, save  # noqa: E402

STEADY = (20, 200_000)   # kararlı durum hesabı: bağımsız koşu x mesaj

TEXT = {"tr": {"rho": r"Model yükü $\rho$", "growth": "Kuyruk büyümesi / $B T_s$",
               "theory": r"beklenen: max(0, $\rho$-1)", "measured": "ölçüm",
               "model_w": "Tahmin edilen bekleme (ms)", "measured_w": "Ölçülen ortalama bekleme (ms)",
               "equal": "tahmin = ölçüm", "a": "(a) Kararlılık", "b": r"(b) Bekleme, $\rho$ < 1",
               "finite": "sonlu koşu (Lindley)"},
        "en": {"rho": r"Model utilization $\rho$", "growth": "Queue growth / $B T_s$",
               "theory": r"expected: max(0, $\rho$-1)", "measured": "measured",
               "model_w": "Predicted wait (ms)", "measured_w": "Measured mean wait (ms)",
               "equal": "predicted = measured", "a": "(a) Stability", "b": r"(b) Waiting, $\rho$ < 1",
               "finite": "finite run (Lindley)"}}


def measured_services(g: grid.Grid, name: str, emulation_ms: float) -> np.ndarray | None:
    """Başka bir ızgarada ölçülen servis süreleri, sensörün imzalama süresine çevrilmiş olarak."""
    folder = g.raw_dir / name
    if not folder.is_dir():
        return None
    cfg = g.configs[name]
    return np.array([metrics.service_ms(cfg, m) - float(m["sign_ms"]) + emulation_ms
                     for m in experiment.read_csv(folder / "messages.csv")])


def build_rows(g: grid.Grid, samples: grid.Grid | None) -> list[dict]:
    rows = []
    for name, cfg in g.configs.items():
        folder = g.raw_dir / name
        if not folder.is_dir():
            continue
        messages = experiment.read_csv(folder / "messages.csv")
        period = cfg.batch * cfg.reading_interval_ms
        service = queueing.service(cfg, grid.costs(cfg))
        rho = queueing.utilization(service.mean, cfg.batch, cfg.reading_interval_ms)
        waits = [float(m["queue_wait_ms"]) for m in messages]
        lat = [float(m["latency_mean_ms"]) for m in messages if m["latency_mean_ms"]]
        # Aynı uzunlukta, boş kuyrukla başlayan koşuların beklenen ortalaması
        draws, _ = queueing.sample_services(service, (400, len(messages)), seed=1)
        finite = float(queueing.lindley_waits(draws, period).mean())
        row = {
            "name": name, "algorithm": cfg.algorithm, "batch": cfg.batch, "loss_pct": cfg.loss_pct,
            "delay_ms": cfg.delay_ms, "fragment_bytes": cfg.fragment_bytes,
            "messages": len(messages), "delivered": len(lat),
            "rho_model": rho, "rho_unlimited_attempts": service.unlimited_mean / period,
            "rho_measured": statistics.fmean(metrics.service_ms(cfg, m) for m in messages) / period,
            "cs2_model": service.cs2, "success_model": service.success_rate,
            "status": ("kararsız" if rho >= 1 else "kararlı, başarı >= %99" if service.success_rate >= 0.99
                       else "kararlı, başarı < %99"),
            # İlk mesaj hiç beklemediği için son bekleme / (M-1) mesaj başına büyümedir
            "growth_ms": waits[-1] / (len(waits) - 1),
            "growth_expected_ms": max(0.0, service.mean - period), "period_ms": period,
            "wait_measured_ms": statistics.fmean(waits), "wait_finite_ms": finite,
            "wait_kingman_ms": queueing.kingman_wait(rho, service.cs2, service.mean),
            "wait_klb_ms": queueing.klb_wait(rho, service.cs2, service.mean),
            "latency_measured_ms": statistics.fmean(lat) if lat else "",
            "latency_no_queue_model_ms": analytic.predict(cfg, grid.costs(cfg), g.deadline_ms)
            .latency_mean_ms,
        }
        # Gerçek kararlı durum: aynı dağılımla çok uzun koşular, ilk %20'si ısınma diye atılır.
        # Bu uzunluktaki koşunun beklentisi bunun çok altındaysa ortalama henüz oturmamıştır.
        steady = float("inf")
        if rho < 1:
            draws, _ = queueing.sample_services(service, STEADY, seed=3)
            steady = float(queueing.lindley_waits(draws, period)[:, STEADY[1] // 5:].mean())
        row["wait_steady_ms"] = steady
        row["steady_state"] = rho < 1 and not (steady > 100 and finite < 0.8 * steady)
        if samples:
            s = measured_services(samples, name, cfg.sign_emulation_ms)
            if s is None:
                row["wait_lindley_samples_ms"] = ""
            else:   # ölçülen örnekleri yerine koyarak çek, aynı uzunlukta koşular kur
                boot = np.random.default_rng(2).choice(s, (400, len(messages)))
                row["wait_lindley_samples_ms"] = float(queueing.lindley_waits(boot, period).mean())
        rows.append(row)
    return rows


def print_stability(rows: list[dict]) -> None:
    unstable = [r for r in rows if r["rho_model"] >= 1]
    print(f"\n{len(rows)} yapılandırma; rho >= 1: model {len(unstable)}, "
          f"ölçüm {sum(r['rho_measured'] >= 1 for r in rows)}, "
          f"sınırsız deneme (1/q) varsayılsa {sum(r['rho_unlimited_attempts'] >= 1 for r in rows)}")
    for status in ("kararlı, başarı >= %99", "kararlı, başarı < %99", "kararsız"):
        print(f"  {status:<28}{sum(r['status'] == status for r in rows):>5}")
    print(f"\n{'rho aralığı':<14}{'sayı':>5}{'kuyruk büyümesi (ms/mesaj): ölçülen':>38}{'beklenen':>10}")
    edges = [0, 0.5, 0.7, 0.9, 1, 1.1, 1.5, 3, float("inf")]
    for low, high in zip(edges, edges[1:]):
        group = [r for r in rows if low <= r["rho_model"] < high]
        if group:
            print(f"{low:g} - {high:<8g}{len(group):>5}"
                  f"{statistics.fmean(r['growth_ms'] for r in group):>38.1f}"
                  f"{statistics.fmean(r['growth_expected_ms'] for r in group):>10.1f}")


def print_waits(rows: list[dict], min_delivered: int) -> None:
    """Kararsızlar dışarıda: kararlı durum ortalamaları yoktur."""
    stable = [r for r in rows if r["rho_model"] < 1 and r["delivered"] >= min_delivered]
    if len(stable) < 2:
        return
    kinds = [("kuyruk terimi yok", None), ("Kingman", "wait_kingman_ms"), ("KLB", "wait_klb_ms"),
             ("sonlu koşu (Lindley, model)", "wait_finite_ms")]
    if all(r.get("wait_lindley_samples_ms", "") != "" for r in stable):
        kinds.append(("Lindley, ölçülen servis", "wait_lindley_samples_ms"))
    short = [r for r in stable if not r["steady_state"]]
    subsets = [("hepsi", stable)]
    if short:
        subsets += [("kararlı duruma ulaşmayanlar hariç", [r for r in stable if r["steady_state"]]),
                    ("yalnızca kararlı duruma ulaşmayanlar", short)]
    for subset_title, subset in subsets:
        print(f"\nToplam gecikme, rho < 1 ve en az {min_delivered} teslim: {subset_title} "
              f"({len(subset)} yapılandırma)")
        print(f"{'':<30}{'R²':>8}{'MAPE %':>9}{'bekleme ort. (ms)':>19}")
        measured = [r["latency_measured_ms"] for r in subset]
        for title, key in kinds:
            waits = [r[key] if key else 0.0 for r in subset]
            predicted = [r["latency_no_queue_model_ms"] + w for r, w in zip(subset, waits)]
            r2 = stats.r2(measured, predicted) if len(subset) > 1 else float("nan")
            print(f"{title:<30}{r2:>8.3f}{stats.mape(measured, predicted):>9.1f}"
                  f"{statistics.fmean(waits):>19.1f}")
        print(f"{'ölçülen':<30}{'':>17}{statistics.fmean(r['wait_measured_ms'] for r in subset):>19.1f}")

    print(f"\n{'rho':<12}{'sayı':>5}{'ölçülen':>10}{'Kingman':>10}{'KLB':>10}{'sonlu koşu':>12}   (bekleme, ms)")
    for low, high in [(0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 0.95), (0.95, 1)]:
        group = [r for r in stable if low <= r["rho_model"] < high]
        if group:
            values = [statistics.fmean(r[k] for r in group) for k in
                      ("wait_measured_ms", "wait_kingman_ms", "wait_klb_ms", "wait_finite_ms")]
            print(f"{low:g}-{high:<9g}{len(group):>5}{values[0]:>10.0f}{values[1]:>10.0f}"
                  f"{values[2]:>10.0f}{values[3]:>12.0f}")
    print(f"\nKararlı duruma ulaşmayan koşular (sonlu koşu beklentisi < 0,8 x kararlı durum): {len(short)}")
    print(f"{'':<34}{'rho':>6}{'ölçülen':>9}{'sonlu':>8}{'kararlı':>9}{'KLB':>8}   (bekleme, ms)")
    for r in short:
        print(f"{r['name']:<34}{r['rho_model']:>6.3f}{r['wait_measured_ms']:>9.0f}"
              f"{r['wait_finite_ms']:>8.0f}{r['wait_steady_ms']:>9.0f}{r['wait_klb_ms']:>8.0f}")

    wrong = [r for r in stable if r["steady_state"] and r["wait_klb_ms"] > 100
             and r["wait_steady_ms"] < 0.8 * r["wait_klb_ms"]]
    if wrong:
        print(f"Koşusu yeterli ama KLB'nin belirgin fazla tahmin ettiği: {len(wrong)}")
        for r in wrong:
            print(f"{r['name']:<34}{r['rho_model']:>6.3f}{r['wait_measured_ms']:>9.0f}"
                  f"{r['wait_finite_ms']:>8.0f}{r['wait_steady_ms']:>9.0f}{r['wait_klb_ms']:>8.0f}")


def draw(rows: list[dict], path: Path, t: dict) -> None:
    fig, (left, right) = plt.subplots(1, 2, figsize=(WIDTH, 3.1), layout="constrained")
    rho = [r["rho_model"] for r in rows]
    left.plot(rho, [r["growth_ms"] / r["period_ms"] for r in rows], "o", color="#257de0", ms=2.8,
              mec="white", mew=0.3, label=t["measured"])
    line = np.linspace(0, 3, 200)
    left.plot(line, np.maximum(0, line - 1), color=INK, lw=1, label=t["theory"])
    left.axvline(1, color=INK, lw=0.7, ls=":")
    left.set(xlim=(0, 3), ylim=(-0.1, 2.2), xlabel=t["rho"], ylabel=t["growth"], title=t["a"])
    left.legend(frameon=False, loc="upper left")

    stable = [r for r in rows if r["rho_model"] < 1 and r["wait_measured_ms"] > 1]
    for key, color, marker, label in [("wait_kingman_ms", "#f47230", "^", "Kingman"),
                                      ("wait_klb_ms", "#257de0", "o", "KLB"),
                                      ("wait_finite_ms", "#00b894", "s", t["finite"])]:
        points = [r for r in stable if r[key] > 0.1]
        right.plot([r[key] for r in points], [r["wait_measured_ms"] for r in points], marker,
                   color=color, ms=3, mec="white", mew=0.3, label=label)
    right.plot([1, 1e5], [1, 1e5], color=INK, lw=0.8, label=t["equal"])
    right.set(xscale="log", yscale="log", xlim=(1, 1e5), ylim=(1, 1e5), xlabel=t["model_w"],
              ylabel=t["measured_w"], title=t["b"])
    right.legend(frameon=False, loc="upper left")
    save(fig, path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Kararlılık ve kuyruk modelini doğrular")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "grid.yaml")
    parser.add_argument("--samples", type=Path, help="servis süresi örneklerinin alınacağı ızgara")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--lang", choices=list(TEXT), default="tr", help="grafiklerin dili")
    args = parser.parse_args()
    g = grid.load(args.grid)
    if any(not c.reading_interval_ms for c in g.configs.values()):
        sys.exit("HATA: bu ızgarada okuma aralığı 0; kuyruk analizi yapılamaz.")
    rows = build_rows(g, grid.load(args.samples) if args.samples else None)
    if not rows:
        sys.exit(f"HATA: {g.raw_dir} altında ölçüm yok.")
    print(f"{args.grid.name}: {len(rows)}/{len(g.configs)} yapılandırma ölçülmüş")
    print_stability(rows)
    print_waits(rows, min_delivered=10)
    args.results.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.results / f"queue_{args.grid.stem}.csv", rows)
    figures = args.results / "figures" / ("" if args.lang == "tr" else args.lang)
    draw(rows, figures / f"queue_{args.grid.stem}.pdf", TEXT[args.lang])


if __name__ == "__main__":
    main()
