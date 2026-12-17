#!/usr/bin/env python3
"""data/raw/ altındaki ham ölçümlerden yapılandırma başına özet tablo üretir (sudo gerekmez).

Kullanım:
    .venv/bin/python scripts/summarize.py [--deadline-ms 2000]

Ölçüm sürerken de çalıştırılabilir; yalnızca tamamlanan yapılandırmalar sayılır.
"""

import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from src import config, experiment, grid, metrics  # noqa: E402


def build_summary(configs: dict, raw_dir: Path, deadline_ms: float) -> list[dict]:
    """Izgaradaki tamamlanmış her yapılandırma için bir özet satırı."""
    rows = []
    for name in configs:
        folder = raw_dir / name
        if folder.is_dir():
            rows.append(metrics.summarize(
                config.load(folder / "config.toml"), experiment.read_csv(folder / "messages.csv"),
                experiment.read_csv(folder / "readings.csv"), deadline_ms))
    return rows


def print_overview(rows: list[dict], total: int) -> None:
    """Ekrana sığacak genel bakış: algoritma x kayıp, diğer eksenler üzerinden ortalama."""
    print(f"\nTamamlanan: {len(rows)}/{total} yapılandırma")
    losses = sorted({r["loss_pct"] for r in rows})
    for title, key in [("Ortalama başarı oranı (%)", "success_rate"),
                       ("Deadline'ı kaçıran okumalar (%), teslim edilmeyenler dahil",
                        "deadline_miss_rate")]:
        print(f"\n{title}\n{'kayıp':<20}" + "".join(f"{f'%{p}':>8}" for p in losses))
        for alg in dict.fromkeys(r["algorithm"] for r in rows):
            cells = []
            for p in losses:
                values = [r[key] for r in rows if r["algorithm"] == alg and r["loss_pct"] == p]
                cells.append(f"{100 * statistics.mean(values):>8.1f}" if values else f"{'-':>8}")
            print(f"{alg:<20}" + "".join(cells))
    overloaded = sum(r["overloaded"] is True for r in rows)
    print(f"\nAşırı yüklü (utilization > 1): {overloaded}. Bunlarda toplam gecikme mesaj sayısıyla "
          "büyür; latency_no_queue_mean_ms sütununu kullanın.")


def write_summary(g: grid.Grid, raw_dir: Path, out: Path, deadline_ms: float) -> None:
    rows = build_summary(g.configs, raw_dir, deadline_ms)
    if not rows:
        print("Henüz tamamlanmış yapılandırma yok.")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(out, rows)
    experiment.give_to_user(out)
    print_overview(rows, len(g.configs))
    print(f"Özet tablo: {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Yapılandırma başına özet tablo üretir")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "grid.yaml")
    parser.add_argument("--raw", type=Path, help="varsayılan: ızgara dosyasındaki raw_dir")
    parser.add_argument("--out", type=Path, help="varsayılan: results/<ızgara adı>_summary.csv")
    parser.add_argument("--deadline-ms", type=float, help="varsayılan: ızgara dosyasındaki değer")
    args = parser.parse_args()
    g = grid.load(args.grid)
    write_summary(g, args.raw or g.raw_dir, args.out or ROOT / "results" / f"{args.grid.stem}_summary.csv",
                  g.deadline_ms if args.deadline_ms is None else args.deadline_ms)


if __name__ == "__main__":
    main()
