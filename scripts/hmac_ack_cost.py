#!/usr/bin/env python3
"""Demo sürümündeki HMAC'li ACK ve tazelik kontrolünün enerji maliyeti (yalnızca hesap, ağ yok).

Kullanım: .venv/bin/python scripts/hmac_ack_cost.py
Ayarlar: configs/demo.yaml (security), configs/device.yaml

Teslim edilen her mesaj için sensöre:
  - alınan ACK 'hmac_tag_bytes' byte uzar          -> tag * E_byte(alma)
  - ACK'in etiketini doğrular (HMAC-SHA256)          -> bloklar * cycle/blok * E_cycle
Okuma başına ek = mesaj başına ek * başarı / B. Başarı burada 1 alındı (en fazla %1 fazla tahmin).
Tazelik için ek byte yok (mesaj ID'si imzalı). Kayıp modeli değişmez: q parça sayısına bağlıdır,
ACK'in uzunluğuna değil. ACK'in hatta kalma süresi tag*8/hız kadar uzar (deneme süresine eklenir).

Referans: selection.csv'deki bütün enerji seçimleri (747 durum).
Çıktı: results/hmac_ack_cost.csv
"""

import csv
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from src import device, experiment, selector  # noqa: E402
from src.protocol_v2 import hmac_extra_uj  # noqa: E402

SEC = yaml.safe_load((ROOT / "configs" / "demo.yaml").read_text())["security"]


def extra_per_message_uj(dev: device.Device, cycle_scale: float) -> tuple[float, float]:
    """(radyo, işlemci) eki, teslim edilen mesaj başına, µJ. Demo sensörü de aynısını kullanır."""
    radio, cpu = hmac_extra_uj(dev, SEC)
    return radio, cpu * cycle_scale


def main() -> None:
    dev = device.load()
    with (ROOT / "results" / "selection.csv").open(newline="") as f:
        chosen = [r for r in csv.DictReader(f) if r["objective"] == "enerji" and r["algorithm"]]
    rate = selector.load_settings().link["rate_kbit"]
    rows = []
    for scale in SEC["cycle_sensitivity"]:
        radio, cpu = extra_per_message_uj(dev, scale)
        for batch in sorted({int(r["batch"]) for r in chosen}) + ["hepsi"]:
            cases = [r for r in chosen if batch == "hepsi" or int(r["batch"]) == batch]
            rel = [100 * (radio + cpu) / int(r["batch"]) / float(r["energy_uj"]) for r in cases]
            rows.append({"cycle_scale": scale, "batch": batch, "cases": len(cases),
                         "radio_uj_per_message": round(radio, 2), "cpu_uj_per_message": round(cpu, 2),
                         "extra_uj_per_reading": "" if batch == "hepsi" else round((radio + cpu) / batch, 2),
                         "mean_increase_pct": round(statistics.fmean(rel), 3),
                         "max_increase_pct": round(max(rel), 3)})
    experiment.write_csv(ROOT / "results" / "hmac_ack_cost.csv", rows)
    ack_ms = SEC["hmac_tag_bytes"] * 8 / rate
    print(f"ACK +{SEC['hmac_tag_bytes']} byte: hatta +{ack_ms:.3f} ms / deneme; tazelik: "
          f"+{SEC['freshness_extra_bytes']} byte")
    print(f"{'cycle katı':>10}{'B':>7}{'durum':>7}{'radyo µJ':>10}{'CPU µJ':>9}{'µJ/okuma':>10}"
          f"{'ort. %':>9}{'en çok %':>10}")
    for r in rows:
        print(f"{r['cycle_scale']:>10}{r['batch']:>7}{r['cases']:>7}{r['radio_uj_per_message']:>10}"
              f"{r['cpu_uj_per_message']:>9}{r['extra_uj_per_reading']:>10}{r['mean_increase_pct']:>9}"
              f"{r['max_increase_pct']:>10}")


if __name__ == "__main__":
    main()
