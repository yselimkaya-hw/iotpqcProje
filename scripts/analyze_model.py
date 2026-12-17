#!/usr/bin/env python3
"""Analitik modeli ızgara ölçümleriyle karşılaştırır: hata ölçüleri, en çok sapanlar, grafikler.

Kullanım (sudo gerekmez):
    .venv/bin/python scripts/analyze_model.py              # Türkçe grafikler
    .venv/bin/python scripts/analyze_model.py --lang en    # İngilizce grafikler

Çıktılar:
    results/model_vs_measured.csv   yapılandırma başına ölçüm ve tahmin
    results/figures/*.pdf           (İngilizce: results/figures/en/)
"""

import argparse
import math
import statistics
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from matplotlib.lines import Line2D  # noqa: E402

from src import experiment, grid, metrics, stats  # noqa: E402
from src.model.analytic import Costs, predict  # noqa: E402
from src.plotting import INK, MUTED, plt  # noqa: E402

MIN_DELIVERED = 10   # bundan az teslim varsa ortalama gecikme güvenilmez (içi boş işaretçi)

# B sıralı bir büyüklük: tek renk, açıktan koyuya. İşaretçi şekli siyah-beyaz baskı içindir.
BATCH_STYLE = {1: ("#84b9f3", "o"), 2: ("#519ced", "s"), 5: ("#2370cd", "^"),
               10: ("#1757ac", "D"), 20: ("#0e3d7e", "v")}

TEXT = {
    "tr": {"loss": "Tek yön kayıp oranı p (%)", "success": "Mesaj başarı oranı (%)",
           "latency": "Ortalama gecikme, kuyruk hariç (ms)",
           "miss": "Deadline ihlali, kuyruk hariç (%)", "measured": "ölçüm", "model": "model",
           "few": f"ölçüm (<{MIN_DELIVERED} teslim)", "predicted": "Tahmin edilen gecikme (ms)",
           "observed": "Ölçülen ortalama gecikme (ms)", "no_queue": "(a) Kuyruk bekleme hariç",
           "total": "(b) Kuyruk bekleme dahil", "ok": "ağ yetişiyor", "over": "aşırı yüklü",
           "equal": "tahmin = ölçüm"},
    "en": {"loss": "One-way loss rate p (%)", "success": "Message success rate (%)",
           "latency": "Mean latency, excluding queueing (ms)",
           "miss": "Deadline violations, excluding queueing (%)", "measured": "measured",
           "model": "model", "few": f"measured (<{MIN_DELIVERED} delivered)",
           "predicted": "Predicted latency (ms)", "observed": "Measured mean latency (ms)",
           "no_queue": "(a) Excluding queueing delay", "total": "(b) Including queueing delay",
           "ok": "stable", "over": "overloaded", "equal": "predicted = measured"},
}

# --- veri ---

def load(g: grid.Grid, raw_dir: Path) -> tuple[list[dict], dict[str, Costs]]:
    """Her yapılandırmanın ölçümünü ve tahminini tek satırda birleştirir."""
    measured, samples = {}, {}
    for name, cfg in g.configs.items():
        messages = experiment.read_csv(raw_dir / name / "messages.csv")
        readings = experiment.read_csv(raw_dir / name / "readings.csv")
        measured[name] = metrics.summarize(cfg, messages, readings, g.deadline_ms)
        s = samples.setdefault(cfg.algorithm, {"size": [], "sign": [], "verify": []})
        s["size"] += [int(m["signature_bytes"]) for m in messages]
        s["sign"] += [float(m["sign_ms"]) for m in messages]
        s["verify"] += [float(m["verify_ms"]) for m in messages if m["verify_ms"]]
    # Modelin ölçümden aldığı tek girdi: imza boyutu ve CPU süreleri. Gecikmeye uydurma yok.
    costs = {alg: Costs(round(statistics.fmean(s["size"])), statistics.fmean(s["sign"]),
                        statistics.fmean(s["verify"]),
                        tuple((size, c / len(s["size"])) for size, c in sorted(Counter(s["size"]).items())))
             for alg, s in samples.items()}
    rows = []
    for name, cfg in g.configs.items():
        m, p = measured[name], predict(cfg, costs[cfg.algorithm], g.deadline_ms)
        delivered = round(m["success_rate"] * m["messages"])
        rows.append({
            "name": name, "algorithm": cfg.algorithm, "batch": cfg.batch, "loss_pct": cfg.loss_pct,
            "delay_ms": cfg.delay_ms, "fragment_bytes": cfg.fragment_bytes,
            "messages": m["messages"], "delivered": delivered, "n": p.n, "q": p.q,
            "overloaded": m["overloaded"], "utilization": m["utilization"],
            "success_measured": m["success_rate"], "success_model": p.success_rate,
            "attempts_measured": m["attempts_mean"], "attempts_model": p.attempts_mean,
            "latency_no_queue_measured_ms": m["latency_no_queue_mean_ms"],
            "latency_total_measured_ms": m["latency_mean_ms"],
            "latency_model_ms": p.latency_mean_ms,
            # Ortalamanın, yalnızca deneme sayısının rastgeleliğinden beklenen standart hatası
            "latency_model_se_ms": p.latency_std_ms / math.sqrt(delivered) if delivered else "",
            "miss_no_queue_measured": m["deadline_miss_no_queue_rate"],
            "miss_total_measured": m["deadline_miss_rate"], "miss_model": p.deadline_miss_rate,
        })
    return rows, costs


# --- hata ölçüleri ve sapmalar ---

def print_errors(rows: list[dict]) -> None:
    delivered = [r for r in rows if r["delivered"]]
    reliable = [r for r in rows if r["delivered"] >= MIN_DELIVERED]
    stable = [r for r in reliable if not r["overloaded"]]
    over = [r for r in reliable if r["overloaded"]]
    latency, total = "latency_no_queue_measured_ms", "latency_total_measured_ms"
    table = [
        ("Başarı oranı", rows, "success_measured", "success_model"),
        ("Ortalama deneme", rows, "attempts_measured", "attempts_model"),
        ("Gecikme, kuyruk hariç", delivered, latency, "latency_model_ms"),
        (f"  yalnızca >={MIN_DELIVERED} teslim", reliable, latency, "latency_model_ms"),
        (f"Gecikme, kuyruk dahil (>={MIN_DELIVERED})", reliable, total, "latency_model_ms"),
        ("  ağ yetişiyor", stable, total, "latency_model_ms"),
        ("  aşırı yüklü", over, total, "latency_model_ms"),
        ("Deadline ihlali, kuyruk hariç", rows, "miss_no_queue_measured", "miss_model"),
        ("Deadline ihlali, kuyruk dahil", rows, "miss_total_measured", "miss_model"),
    ]
    print(f"\n{'':<34}{'yapıl.':>7}{'R²':>9}{'MAPE %':>9}{'MAE':>10}")
    for title, subset, m_key, p_key in table:
        if not subset:   # ör. okuma aralığı 0 olan ızgarada "aşırı yüklü" grubu boştur
            continue
        m, p = [r[m_key] for r in subset], [r[p_key] for r in subset]
        print(f"{title:<34}{len(subset):>7}{stats.r2(m, p):>9.3f}{stats.mape(m, p):>9.1f}"
              f"{stats.mae(m, p):>10.3f}")


def print_deviations(rows: list[dict], count: int) -> None:
    """En çok sapanlar. z = sapma / beklenen rastgele dalgalanma; |z| < 2 ise rastlantı olağandır."""
    def show(title, subset, m_key, p_key, scale, score, z):
        print(f"\n{title}\n{'yapılandırma':<38}{'teslim':>7}{'ölçüm':>9}{'model':>9}{'fark %':>9}{'z':>7}")
        for r in sorted(subset, key=score, reverse=True)[:count]:
            m, p, zr = scale * r[m_key], scale * r[p_key], z(r)
            print(f"{r['name']:<38}{r['delivered']:>4}/{r['messages']}{m:>9.1f}{p:>9.1f}"
                  f"{100 * (p - m) / m if m else math.nan:>9.1f}"
                  f"{zr if zr is not None else math.nan:>7.1f}")

    def latency_z(key):
        def z(r):
            se = r["latency_model_se_ms"]
            return (r[key] - r["latency_model_ms"]) / se if se else None
        return z

    def success_z(r):
        p = r["success_model"]
        se = math.sqrt(p * (1 - p) / r["messages"])
        return (r["success_measured"] - p) / se if se > 1e-9 else None

    def error(key):
        return lambda r: abs(r["latency_model_ms"] - r[key]) / r[key]

    delivered = [r for r in rows if r["delivered"]]
    latency, total = "latency_no_queue_measured_ms", "latency_total_measured_ms"
    show("Başarı oranı (%), mutlak farka göre", rows, "success_measured", "success_model", 100,
         lambda r: abs(r["success_measured"] - r["success_model"]), success_z)
    show("Gecikme (ms), kuyruk hariç", delivered, latency, "latency_model_ms", 1,
         error(latency), latency_z(latency))
    show(f"Gecikme (ms), kuyruk hariç, >={MIN_DELIVERED} teslim",
         [r for r in rows if r["delivered"] >= MIN_DELIVERED], latency, "latency_model_ms", 1,
         error(latency), latency_z(latency))
    show("Gecikme (ms), kuyruk DAHİL", delivered, total, "latency_model_ms", 1,
         error(total), latency_z(total))

    for title, z, subset in [("başarı", success_z, [r for r in rows if 0.05 < r["success_model"] < 0.95]),
                             ("gecikme, kuyruk hariç", latency_z(latency),
                              [r for r in delivered if r["delivered"] >= MIN_DELIVERED
                               and r["attempts_model"] > 1.1])]:
        zs = [z(r) for r in subset]
        print(f"\nz dağılımı, {title} ({len(zs)} yapılandırma): ortalama {statistics.fmean(zs):+.2f}, "
              f"std {statistics.pstdev(zs):.2f}, |z|>2 oranı %{100 * sum(abs(x) > 2 for x in zs) / len(zs):.1f}"
              "  (yalnızca rastlantıysa: 0, 1, yaklaşık %5)")


# --- grafikler ---

def legend(fig, t: dict, few: bool) -> None:
    handles = [Line2D([], [], color=c, marker=m, ms=4, lw=1.2, label=f"B = {b}")
               for b, (c, m) in BATCH_STYLE.items()]
    handles += [Line2D([], [], color=MUTED, lw=1.2, label=t["model"]),
                Line2D([], [], color=MUTED, marker="o", ms=4, lw=0, label=t["measured"])]
    if few:
        handles.append(Line2D([], [], color=MUTED, marker="o", ms=4, lw=0, mfc="white",
                              label=t["few"]))
    fig.legend(handles=handles, loc="outside upper center", ncols=len(handles), frameon=False,
               handlelength=1.6, columnspacing=1.2)


def panels(g, costs, path, t, row_values, row_label, select, curve, ylabel, height, *,
           log=False, few=False) -> None:
    """Küçük çoklu grafik: sütunlar algoritma, satırlar row_values. Çizgi model, işaretçi ölçüm.

    select(satır_değeri, algoritma, B) -> [(p, değer, alt, üst, dolu mu)]
    curve(tahmin) -> modelin çizilecek değeri
    """
    algorithms = list(costs)
    losses = sorted({c.loss_pct for c in g.configs.values()})
    fine = [losses[-1] * i / 80 for i in range(81)]
    fig, axes = plt.subplots(len(row_values), len(algorithms), sharex=True, sharey=True,
                             figsize=(7.16, height), layout="constrained", squeeze=False)
    for i, value in enumerate(row_values):
        for j, alg in enumerate(algorithms):
            ax = axes[i][j]
            for b, (color, marker) in BATCH_STYLE.items():
                base = next(c for c in g.configs.values() if c.algorithm == alg and c.batch == b
                            and row_label(c) == value)
                ax.plot(fine, [curve(predict(replace(base, loss_pct=p), costs[alg], g.deadline_ms))
                               for p in fine], color=color, lw=1.2, zorder=2)
                for p, y, low, high, filled in select(value, alg, b):
                    if low is not None:
                        ax.plot([p, p], [low, high], color=color, lw=0.6, alpha=0.7, zorder=2.5)
                    ax.plot(p, y, marker, color=color, ms=3.6, mfc=color if filled else "white",
                            mec=color if not filled else "white", mew=0.7 if not filled else 0.4,
                            zorder=3)
            if i == 0:
                ax.set_title(alg.replace("-SHA2", ""), color=INK)
            if j == len(algorithms) - 1:
                name, unit = ("f", "byte") if isinstance(value, str) else ("D", "ms")
                ax.annotate(f"{name} = {value} {unit}", (1.04, 0.5), xycoords="axes fraction",
                            rotation=270, va="center", fontsize=8)
            ax.set_xticks([0, 5, 10, 15, 20])
            if log:
                ax.set_yscale("log")
            else:
                ax.set_ylim(-4, 104)
    fig.supxlabel(t["loss"], fontsize=8)
    fig.supylabel(ylabel, fontsize=8)
    legend(fig, t, few)
    fig.savefig(path)
    plt.close(fig)


def scatter(rows, path, t) -> None:
    """Tahmin - ölçüm: solda kuyruk hariç, sağda dahil."""
    reliable = [r for r in rows if r["delivered"] >= MIN_DELIVERED]
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 3.4), sharex=True, sharey=True,
                             layout="constrained")
    for ax, key, title in [(axes[0], "latency_no_queue_measured_ms", t["no_queue"]),
                           (axes[1], "latency_total_measured_ms", t["total"])]:
        for over, color, marker, label in [(True, "#f47230", "^", t["over"]),
                                           (False, "#257de0", "o", t["ok"])]:
            points = [r for r in reliable if r["overloaded"] is over]
            ax.plot([r["latency_model_ms"] for r in points], [r[key] for r in points], marker,
                    color=color, ms=3, mec="white", mew=0.3, label=label)
        limits = (20, 2e5)
        ax.plot(limits, limits, color=INK, lw=0.8, zorder=3, label=t["equal"])
        ax.set(xscale="log", yscale="log", xlim=(20, 2e4), ylim=limits, title=title,
               xlabel=t["predicted"])
    axes[0].set_ylabel(t["observed"])
    axes[0].legend(frameon=False, loc="upper left")
    fig.savefig(path)
    plt.close(fig)


def draw_all(g, rows, costs, out: Path, lang: str) -> None:
    t = TEXT[lang]
    out.mkdir(parents=True, exist_ok=True)
    delays = sorted({r["delay_ms"] for r in rows})
    sizes = sorted({r["fragment_bytes"] for r in rows})

    def pick(**where):
        return [r for r in rows if all(r[k] == v for k, v in where.items())]

    def success(f, alg, b):
        # Başarı gecikmeye bağlı değil: dört gecikme değeri birleştirilir (nokta başına 120 mesaj).
        for p in sorted({r["loss_pct"] for r in rows}):
            group = pick(fragment_bytes=int(f), algorithm=alg, batch=b, loss_pct=p)
            ok, total = sum(r["delivered"] for r in group), sum(r["messages"] for r in group)
            low, high = stats.wilson(ok, total)
            yield p, 100 * ok / total, 100 * low, 100 * high, True

    panels(g, costs, out / "success_rate.pdf", t, [str(f) for f in sizes],
           lambda c: str(c.fragment_bytes), success, lambda x: 100 * x.success_rate,
           t["success"], 3.3)

    for f in sizes:
        sub = grid.Grid({n: c for n, c in g.configs.items() if c.fragment_bytes == f},
                        g.deadline_ms, g.seed)

        def latency(delay, alg, b):
            for r in pick(fragment_bytes=f, algorithm=alg, batch=b, delay_ms=delay):
                if r["delivered"]:
                    yield (r["loss_pct"], r["latency_no_queue_measured_ms"], None, None,
                           r["delivered"] >= MIN_DELIVERED)

        def miss(delay, alg, b):
            for r in pick(fragment_bytes=f, algorithm=alg, batch=b, delay_ms=delay):
                yield r["loss_pct"], 100 * r["miss_no_queue_measured"], None, None, True

        panels(sub, costs, out / f"latency_f{f}.pdf", t, delays, lambda c: c.delay_ms, latency,
               lambda x: x.latency_mean_ms, t["latency"], 6.2, log=True, few=True)
        panels(sub, costs, out / f"deadline_f{f}.pdf", t, delays, lambda c: c.delay_ms, miss,
               lambda x: 100 * x.deadline_miss_rate, t["miss"], 6.2)
    scatter(rows, out / "latency_scatter.pdf", t)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analitik modeli ölçümlerle karşılaştırır")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "grid.yaml")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--lang", choices=list(TEXT), default="tr", help="grafiklerin dili")
    parser.add_argument("--top", type=int, default=10, help="listelenecek en çok sapan sayısı")
    args = parser.parse_args()

    g = grid.load(args.grid)
    missing = [n for n in g.configs if not (args.raw / n).is_dir()]
    if missing:
        sys.exit(f"HATA: {len(missing)} yapılandırmanın ölçümü yok (örnek: {missing[0]})")
    rows, costs = load(g, args.raw)

    print("Model girdileri (ölçümden): imza boyutu, imzalama ve doğrulama süresi")
    for alg, c in costs.items():
        print(f"  {alg:<20}{c.sig_bytes:>6} byte{c.sign_ms:>9.2f} ms{c.verify_ms:>7.2f} ms")
    print_errors(rows)
    print_deviations(rows, args.top)

    args.results.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.results / "model_vs_measured.csv", rows)
    figures = args.results / "figures" / ("" if args.lang == "tr" else args.lang)
    draw_all(g, rows, costs, figures, args.lang)
    print(f"\nTablo: {args.results / 'model_vs_measured.csv'}\nGrafikler: {figures}")


if __name__ == "__main__":
    main()
