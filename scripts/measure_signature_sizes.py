#!/usr/bin/env python3
"""Falcon imza uzunluğu dağılımını liboqs ile ölçer (sudo gerekmez).

Kullanım: .venv/bin/python scripts/measure_signature_sizes.py

Uzunluk anahtara ve imzadaki rastgeleliğe bağlıdır; bu yüzden çok sayıda anahtar denenir.
liboqs sistemin rastgele sayı üretecini kullandığı için seed verilemez: ölçüm tekrarlandığında
sayılar biraz oynar. Modelin hep aynı girdiyi kullanması için sonuç repoya yazılır.

Çıktı: data/signature_sizes/<algoritma>.csv   (uzunluk, kaç imzada görüldüğü)
"""

import argparse
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import experiment, signatures  # noqa: E402

PADDED_BYTES = 666


def main() -> None:
    parser = argparse.ArgumentParser(description="İmza uzunluğu dağılımını ölçer")
    parser.add_argument("--algorithms", nargs="+", default=["Falcon-512", "Falcon-padded-512"])
    parser.add_argument("--keys", type=int, default=100)
    parser.add_argument("--per-key", type=int, default=1000)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "signature_sizes")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    for alg in args.algorithms:
        counts, key_means, sign_s = Counter(), [], 0.0
        for _ in range(args.keys):
            public_key, secret_key = signatures.keygen(alg)
            sizes, started = [], time.perf_counter()
            for _ in range(args.per_key):
                signature = signatures.sign(alg, os.urandom(32), secret_key)
                sizes.append(len(signature))
            sign_s += time.perf_counter() - started
            counts.update(sizes)
            key_means.append(statistics.fmean(sizes))
        total = counts.total()
        experiment.write_csv(args.out / f"{alg}.csv",
                             [{"signature_bytes": s, "count": counts[s]} for s in sorted(counts)])
        mean = sum(s * c for s, c in counts.items()) / total
        std = (sum(c * (s - mean) ** 2 for s, c in counts.items()) / total) ** 0.5
        over = sum(c for s, c in counts.items() if s > PADDED_BYTES)
        print(f"{alg}: {total} imza, {args.keys} anahtar; ortalama {mean:.2f}, std {std:.2f}, "
              f"en kısa {min(counts)}, en uzun {max(counts)} byte")
        print(f"    anahtar ortalamaları {min(key_means):.2f} - {max(key_means):.2f}; "
              f"{PADDED_BYTES} byte'ı aşan {over} (%{100 * over / total:.3f}); "
              f"imzalama ort. {1000 * sign_s / total:.3f} ms")


if __name__ == "__main__":
    main()
