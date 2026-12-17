#!/usr/bin/env python3
"""Sabit uzunluklu Falcon'un ağ ölçümünü modelle karşılaştırır (sudo gerekmez).

Kullanım:
    .venv/bin/python scripts/analyze_falcon_padded.py --predict   # koşudan ÖNCE: öngörüler
    .venv/bin/python scripts/analyze_falcon_padded.py             # koşudan sonra

Her koşulda başarı, ortalama deneme ve ortalama servis süresi karşılaştırılır. "netem" sütunu,
çekirdeğin kayıp üretecinin o seed'de vereceği kayıplarla hesaplanan değerdir: ölçüm modelden
saparsa sapmanın seed rastlantısı mı yoksa hata mı olduğunu gösterir.

Çıktı: results/falcon_padded_check.csv
"""

import argparse
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src import experiment, grid, metrics, netem_prng, stats  # noqa: E402
from src.model import analytic, queueing  # noqa: E402


def expectation(cfg) -> dict:
    """Modelin beklediği değerler, standart sapmaları ve bu seed için netem hesabı."""
    costs = grid.costs(cfg)
    group, = analytic.size_groups(cfg, costs)      # sabit uzunluk: tek parça sayısı
    q = analytic.attempt_success(group.n, cfg.loss_pct / 100)
    k = np.arange(1, cfg.max_attempts + 1)
    weights = q * (1 - q) ** (k - 1)
    weights[-1] += (1 - q) ** cfg.max_attempts     # K. denemeden sonra vazgeçilir
    attempts = float(weights @ k)
    service = queueing.service(cfg, costs)
    replayed, delivered = netem_prng.replay([group.n] * cfg.messages, cfg.loss_pct, [cfg.seed],
                                            cfg.max_attempts)
    return {"n": group.n, "success": service.success_rate, "attempts": attempts,
            "attempts_std": math.sqrt(float(weights @ (k - attempts) ** 2)),
            "service_ms": service.mean, "service_std": service.mean * math.sqrt(service.cs2),
            "netem_delivered": int(delivered.sum()), "netem_attempts": float(replayed.mean())}


def compare(cfg, messages: list[dict], e: dict) -> dict:
    """z = (ölçüm - model) / modelin beklediği standart hata; |z| < 2 ise sapma olağandır."""
    count = len(messages)
    if {m["fragments"] for m in messages} != {str(e["n"])}:
        sys.exit(f"HATA: {cfg.algorithm} parça sayısı modelle aynı değil")
    delivered = sum(m["success"] == "True" for m in messages)
    attempts = statistics.fmean(int(m["attempts"]) for m in messages)
    service = statistics.fmean(metrics.service_ms(cfg, m) for m in messages)
    low, high = stats.wilson(delivered, count)
    return {"messages": count, "n": e["n"],
            "invalid_signatures": sum(m["receiver_valid"] == "False" for m in messages),
            "success_measured": delivered / count, "success_model": round(e["success"], 5),
            "success_ci_low": round(low, 5), "success_ci_high": round(high, 5),
            "success_model_in_ci": low <= e["success"] <= high,
            "attempts_measured": round(attempts, 4), "attempts_model": round(e["attempts"], 4),
            "attempts_z": round((attempts - e["attempts"]) / (e["attempts_std"] / count ** 0.5), 2),
            "service_measured_ms": round(service, 1), "service_model_ms": round(e["service_ms"], 1),
            "service_error_pct": round(100 * (e["service_ms"] / service - 1), 2),
            "service_z": round((service - e["service_ms"]) / (e["service_std"] / count ** 0.5), 2),
            "delivered": delivered, "netem_delivered": e["netem_delivered"],
            "netem_attempts": round(e["netem_attempts"], 4),
            "same_as_netem": delivered == e["netem_delivered"]
            and abs(attempts - e["netem_attempts"]) < 1e-9}


def main() -> None:
    parser = argparse.ArgumentParser(description="Sabit uzunluklu Falcon'un ağ doğrulaması")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "runs_falcon_padded.yaml")
    parser.add_argument("--predict", action="store_true", help="ölçüm olmadan yalnızca öngörü")
    args = parser.parse_args()
    g = grid.load(args.grid)
    expected = {name: expectation(cfg) for name, cfg in g.configs.items()}
    if args.predict:
        print(f"{'':<36}{'n':>4}{'başarı %':>10}{'deneme':>9}{'servis ms':>11}"
              f"{'netem: teslim':>15}{'deneme':>9}")
        for name, e in expected.items():
            print(f"{name:<36}{e['n']:>4}{100 * e['success']:>10.3f}{e['attempts']:>9.3f}"
                  f"{e['service_ms']:>11.1f}{e['netem_delivered']:>11}/{g.configs[name].messages}"
                  f"{e['netem_attempts']:>9.3f}")
        return

    rows = []
    for name, cfg in g.configs.items():
        folder = g.raw_dir / name
        if not folder.is_dir():
            sys.exit(f"HATA: {folder} yok; önce kampanyayı çalıştırın.")
        rows.append({"name": name, **compare(cfg, experiment.read_csv(folder / "messages.csv"),
                                             expected[name])})
    experiment.write_csv(ROOT / "results" / "falcon_padded_check.csv", rows)
    print(f"{'':<36}{'başarı % (model)':>19}{'deneme (model)':>18}{'z':>6}{'servis ms (model)':>20}"
          f"{'z':>6}{'netem ile aynı':>16}")
    for r in rows:
        print(f"{r['name']:<36}{100 * r['success_measured']:>10.2f} ({100 * r['success_model']:.2f})"
              f"{r['attempts_measured']:>10.3f} ({r['attempts_model']:.3f}){r['attempts_z']:>6.1f}"
              f"{r['service_measured_ms']:>11.1f} ({r['service_model_ms']:.1f}){r['service_z']:>6.1f}"
              f"{'evet' if r['same_as_netem'] else 'HAYIR':>16}")
    print(f"\nModel başarısı %95 güven aralığında: {sum(r['success_model_in_ci'] for r in rows)}"
          f"/{len(rows)}; geçersiz imza: {sum(r['invalid_signatures'] for r in rows)}")
    print(f"Servis süresi R² = "
          f"{stats.r2([r['service_measured_ms'] for r in rows], [r['service_model_ms'] for r in rows]):.4f}, "
          f"|z| > 2 olan: deneme {sum(abs(r['attempts_z']) > 2 for r in rows)}, "
          f"servis {sum(abs(r['service_z']) > 2 for r in rows)}")


if __name__ == "__main__":
    main()
