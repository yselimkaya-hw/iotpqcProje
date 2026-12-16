#!/usr/bin/env python3
"""Tek bir yapılandırmayı uçtan uca çalıştırır ve özetini yazdırır.

Kullanım (önce sudo scripts/net_up.sh):
    sudo .venv/bin/python scripts/run_experiment.py configs/transport_loss10.toml

Çıktılar results/<config adı>/ klasörüne yazılır; önceki çalıştırmanın üzerine yazar:
    messages.csv  mesaj başına bir satır (gönderen + alıcının doğrulama sonucu)
    readings.csv  okuma başına üretim anı ve gecikme
    gateway.csv   alıcının ham kaydı
    config.toml   kullanılan yapılandırma
"""

import argparse
import os
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True   # sudo ile root'a ait __pycache__ bırakma

from src import experiment, metrics  # noqa: E402
from src.config import Config, load  # noqa: E402


def print_summary(cfg: Config, messages: list[dict], readings: list[dict], deadline: float) -> None:
    s = metrics.summarize(cfg, messages, readings, deadline)
    sizes = [int(m["signature_bytes"]) for m in messages]
    ns = [int(m["fragments"]) for m in messages]

    print(f"\n=== {cfg.algorithm}, B={cfg.batch}, d={cfg.reading_bytes}, f={cfg.fragment_bytes}, "
          f"kayıp=%{cfg.loss_pct}, {len(messages)} mesaj")
    print(f"İmza {min(sizes)}-{max(sizes)} byte, mesaj başına {min(ns)}-{max(ns)} parça")
    print(f"{'':<28}{'ölçülen':>10}{'model':>10}")
    print(f"{'Başarı (%)':<28}{100 * s['success_rate']:>10.1f}{100 * s['model_success']:>10.1f}")
    print(f"{'Ortalama deneme':<28}{s['attempts_mean']:>10.2f}{s['model_attempts']:>10.2f}")
    print(f"{'Okuma başına byte':<28}{s['bytes_per_reading']:>10.0f}")

    valid = sum(m["receiver_valid"] == "True" for m in messages)
    invalid = sum(m["receiver_valid"] == "False" for m in messages)
    lost_acks = sum(m["receiver_valid"] == "True" and m["success"] != "True" for m in messages)
    print(f"Alıcı: {valid} mesajın imzası geçerli, {invalid} geçersiz, "
          f"{len(messages) - valid - invalid} hiç tamamlanmadı; "
          f"{lost_acks} mesaj doğrulandı ama ACK'i ulaşmadı")
    if s["latency_mean_ms"] != "":
        queue = statistics.mean(float(m["queue_wait_ms"]) for m in messages)
        print(f"Okuma gecikmesi (yalnızca teslim edilenler): ort {s['latency_mean_ms']:.1f}, "
              f"medyan {s['latency_median_ms']:.1f}, %95 {s['latency_p95_ms']:.1f} ms")
        print(f"  batch bekleme ort {(cfg.batch - 1) / 2 * cfg.reading_interval_ms:.1f} ms, "
              f"önceki mesajı bekleme ort {queue:.1f} ms (bütün mesajlar)")
    print(f"{deadline:.0f} ms deadline'ı kaçıran okumalar (teslim edilmeyenler dahil): "
          f"%{100 * s['deadline_miss_rate']:.1f}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tek bir yapılandırmayı uçtan uca çalıştırır")
    parser.add_argument("config", type=Path)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--deadline-ms", type=float, default=2000)
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("HATA: root yetkisi gerekli: sudo .venv/bin/python scripts/run_experiment.py ...")

    cfg = load(args.config)
    out_dir = args.results.resolve() / args.config.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    minutes = cfg.messages * cfg.batch * cfg.reading_interval_ms / 60000
    print(f"Çalışıyor (en az {minutes:.1f} dakika)...", flush=True)
    try:
        experiment.run(cfg, out_dir)
    except RuntimeError as error:
        sys.exit(f"HATA: {error}")
    experiment.give_to_user(out_dir, *out_dir.iterdir())

    print_summary(cfg, experiment.read_csv(out_dir / "messages.csv"),
                  experiment.read_csv(out_dir / "readings.csv"), args.deadline_ms)
    print(f"Kayıtlar: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
