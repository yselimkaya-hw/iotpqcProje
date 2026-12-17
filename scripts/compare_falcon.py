#!/usr/bin/env python3
"""Değişken (Falcon-512) ve sabit uzunluklu (Falcon-padded-512) imzayı modelle karşılaştırır.

Kullanım (sudo gerekmez): .venv/bin/python scripts/compare_falcon.py
Çıktı: results/falcon_variants.csv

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


def main() -> None:
    parser = argparse.ArgumentParser(description="İki Falcon türünü karşılaştırır")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "falcon_variants.csv")
    args = parser.parse_args()
    table = rows()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.out, table)
    print("Sabit uzunluğun (666 byte) değişkene göre farkı; kayıp %1-20 ortalaması ve en kötüsü")
    print(f"{'f':>4}{'B':>4}{'n değişken':>12}{'n sabit':>9}{'enerji % ort.':>15}{'en çok':>8}"
          f"{'başarı farkı (puan) en çok':>28}")
    for key in dict.fromkeys((r["fragment_bytes"], r["batch"]) for r in table):
        g = [r for r in table if (r["fragment_bytes"], r["batch"]) == key and r["loss_pct"]]
        change = [r["energy_change_pct"] for r in g]
        worst = min(100 * (r["success_padded"] - r["success_variable"]) for r in g)
        print(f"{key[0]:>4}{key[1]:>4}{g[0]['n_variable']:>12.2f}{g[0]['n_padded']:>9}"
              f"{statistics.fmean(change):>15.2f}{max(change):>8.2f}{worst:>28.2f}")


if __name__ == "__main__":
    main()
