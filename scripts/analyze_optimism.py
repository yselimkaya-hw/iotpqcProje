#!/usr/bin/env python3
"""Sınır kampanyasında ölçülen başarı neden modelden biraz düşük? (sudo gerekmez)

Kullanım: .venv/bin/python scripts/analyze_optimism.py

Üç olası sebep ve bir de rastlantı sınanır:
  1. Gereksiz tekrar: ACK yoldayken zaman aşımı dolarsa deneme boşa sayılır.
  2. ACK kaybı parça kaybıyla ilişkiliyse q = (1-p)^(n+1) çarpımı geçersizdir.
  3. netem dışında kayıp (soket tamponu vb.).
  4. Rastlantı: netem'in kayıpları başka seed'lerle baştan hesaplanır (src/netem_prng.py).
Deadline kesmesi burada sebep olamaz: iki taraf da yalnızca "K denemede ulaştı mı" oranıdır.

Çıktı: results/optimism_seeds.csv (seed başına toplam başarı)
"""

import argparse
import math
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import experiment, grid, netem_prng  # noqa: E402
from src.model import queueing  # noqa: E402


def analyze(task) -> dict:
    """Bir yapılandırma: ölçüm sayaçları, kendi seed'iyle ve başka seed'lerle yeniden hesap."""
    raw_dir, name, cfg, other_seeds = task
    messages = experiment.read_csv(raw_dir / name / "messages.csv")
    arrived = {(r["msg_id"], r["attempt"]) for r in experiment.read_csv(raw_dir / name / "gateway.csv")}
    p = cfg.loss_pct / 100
    out = dict.fromkeys(["attempts", "complete", "complete_exp", "complete_var", "acked", "late"], 0)
    margins, fragments = [], []
    for m in messages:
        n, attempts = int(m["fragments"]), int(m["attempts"])
        fragments.append(n)
        complete = sum((m["msg_id"], str(k)) in arrived for k in range(1, attempts + 1))
        whole = (1 - p) ** n
        out["attempts"] += attempts
        out["complete"] += complete
        out["complete_exp"] += attempts * whole
        out["complete_var"] += attempts * whole * (1 - whole)
        if m["success"] == "True":
            out["acked"] += 1
            out["late"] += int(m["ack_attempt"]) != attempts
            last = int(m["send_times_ns"].split(";")[-1])
            margins.append(cfg.wait_ms(n) - (int(m["ack_ns"]) - last) / 1e6)
    # Ölçülen her mesaj, yalnızca netem'in kayıplarıyla birebir açıklanabiliyor mu?
    attempts, delivered = netem_prng.replay(fragments, cfg.loss_pct, [cfg.seed], cfg.max_attempts)
    out["same"] = sum(int(m["attempts"]) == a and (m["success"] == "True") == bool(d)
                      for m, a, d in zip(messages, attempts[:, 0], delivered[:, 0]))
    model = queueing.service(cfg, grid.costs(cfg)).success_rate
    out |= {"name": name, "messages": len(messages), "min_margin": min(margins), "ack_ok": 1 - p,
            "expected": model * len(messages), "variance": len(messages) * model * (1 - model)}
    if other_seeds:
        _, delivered = netem_prng.replay(fragments, cfg.loss_pct, other_seeds, cfg.max_attempts)
        out["simulated"] = delivered.sum(axis=0)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Modelin iyimserliğini inceler")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "runs_boundary.yaml")
    parser.add_argument("--seeds", type=int, default=400, help="denenecek başka seed sayısı")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "optimism_seeds.csv")
    args = parser.parse_args()
    g = grid.load(args.grid)
    # Ana seed değişseydi her yapılandırma hangi seed'i alırdı?
    tasks = [(g.raw_dir, name, cfg,
              [grid.derive_seed(10_000 + i, name) for i in range(args.seeds)])
             for name, cfg in g.configs.items()]
    with ProcessPoolExecutor() as pool:
        rows = list(pool.map(analyze, tasks))

    def total(key):
        return sum(r[key] for r in rows)

    messages, measured, expected = total("messages"), total("acked"), total("expected")
    print(f"{args.grid.name}: {len(rows)} yapılandırma, {messages} mesaj")
    print(f"Başarı: ölçüm %{100 * measured / messages:.3f}, model %{100 * expected / messages:.3f}, "
          f"z = {(measured - expected) / math.sqrt(total('variance')):+.2f}")

    print("\n1. Gereksiz tekrar")
    print(f"   zaman aşımından sonra gelen ACK: {total('late')}; ACK'in zaman aşımına en çok "
          f"yaklaştığı an: {min(r['min_margin'] for r in rows):.1f} ms kala")
    print("\n2. Parça ve ACK kaybı")
    z = (total("complete") - total("complete_exp")) / math.sqrt(total("complete_var"))
    print(f"   bütün parçaları ulaşan deneme: ölçüm {total('complete')}, beklenen "
          f"{total('complete_exp'):.0f} (z = {z:+.2f})")
    ack_exp = sum(r["complete"] * r["ack_ok"] for r in rows)
    ack_var = sum(r["complete"] * r["ack_ok"] * (1 - r["ack_ok"]) for r in rows)
    print(f"   bunlardan ACK'i ulaşan:        ölçüm {measured}, bağımsızsa {ack_exp:.0f} "
          f"(z = {(measured - ack_exp) / math.sqrt(ack_var):+.2f})")
    print("\n3. netem dışında kayıp")
    print(f"   deneme sayısı ve sonucu netem hesabıyla birebir aynı mesaj: {total('same')}/{messages}")

    simulated = [int(v) for v in sum(r["simulated"] for r in rows)]
    mean, std = statistics.fmean(simulated), statistics.stdev(simulated)
    print(f"\n4. Rastlantı: aynı deney {args.seeds} başka seed ile")
    print(f"   başarı ortalaması %{100 * mean / messages:.4f} (model %{100 * expected / messages:.4f}), "
          f"fark {mean - expected:+.1f} mesaj, standart hata {std / math.sqrt(args.seeds):.1f}")
    print(f"   seed'den seed'e std {std:.1f} mesaj; modelin öngördüğü {math.sqrt(total('variance')):.1f}")
    print(f"   ölçülen {measured}; ondan düşük ya da eşit çıkan seed: "
          f"{sum(v <= measured for v in simulated)}/{args.seeds}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.out, [{"seed": 10_000 + i, "delivered": v, "messages": messages}
                                    for i, v in enumerate(simulated)])


if __name__ == "__main__":
    main()
