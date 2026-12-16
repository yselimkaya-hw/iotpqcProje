#!/usr/bin/env python3
"""Her algoritma için anahtar üret -> imzala -> doğrula ve boyutları yazdır.

Kullanım: .venv/bin/python scripts/check_signatures.py [--count 200]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import signatures as sig  # noqa: E402

# SLH-DSA-128s imzalaması çok yavaş ve boyutu zaten sabit; az sayıda örnek yeter.
SLOW = {"SLH-DSA-SHA2-128s": 3}


def check(alg: str, count: int) -> tuple[int, list[int], bool]:
    """(açık anahtar boyutu, imza boyutları, her şey doğru mu) döndürür."""
    public_key, secret_key = sig.keygen(alg)
    sizes, ok = [], True
    for i in range(count):
        message = f"sensor okumasi {i}".encode()
        signature = sig.sign(alg, message, secret_key)
        sizes.append(len(signature))
        ok &= sig.verify(alg, message, signature, public_key)
        # Değiştirilmiş mesaj reddedilmeli; yoksa verify() bir şey kanıtlamaz.
        ok &= not sig.verify(alg, message + b"!", signature, public_key)
    return len(public_key), sizes, ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=200, help="algoritma başına imza sayısı")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count en az 1 olmalı")

    print(f"{'Algoritma':<19}{'Açık anahtar':>13}{'İmza min':>10}{'ort':>9}{'maks':>7}"
          f"{'üst sınır':>11}  Sonuç   (boyutlar byte)")
    all_ok = True
    for alg in sig.ALGORITHMS:
        pk_size, sizes, ok = check(alg, min(args.count, SLOW.get(alg, args.count)))
        all_ok &= ok
        print(f"{alg:<19}{pk_size:>13}{min(sizes):>10}{sum(sizes) / len(sizes):>9.1f}"
              f"{max(sizes):>7}{sig.max_signature_size(alg):>11}  {'TAMAM' if ok else 'HATA'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
