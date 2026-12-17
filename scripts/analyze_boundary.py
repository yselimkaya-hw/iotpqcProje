#!/usr/bin/env python3
"""Uygulanabilirlik sınırında modelin "başarı >= %99" kararını ölçümle karşılaştırır.

Kullanım (sudo gerekmez): .venv/bin/python scripts/analyze_boundary.py
Çıktı: results/boundary_check.csv
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import experiment, grid, selector, stats  # noqa: E402
from src.model import queueing  # noqa: E402


def verdict(model: float, low: float, high: float, target: float) -> str:
    """Ölçümün %95 güven aralığına göre modelin kararı."""
    decision = model >= target
    if low >= target:
        return "doğrulandı" if decision else "UYUŞMUYOR"
    if high < target:
        return "UYUŞMUYOR" if decision else "doğrulandı"
    return "belirsiz"   # güven aralığı %99'u içeriyor: ölçüm iki karara da izin veriyor


def main() -> None:
    parser = argparse.ArgumentParser(description="Sınırdaki başarı oranlarını karşılaştırır")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "runs_boundary.yaml")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "boundary_check.csv")
    args = parser.parse_args()
    g, target = grid.load(args.grid), selector.load_settings().min_on_time
    rows = []
    for name, cfg in g.configs.items():
        if not (g.raw_dir / name).is_dir():
            continue
        messages = experiment.read_csv(g.raw_dir / name / "messages.csv")
        ok = sum(m["success"] == "True" for m in messages)
        model = queueing.service(cfg, grid.costs(cfg)).success_rate
        low, high = stats.wilson(ok, len(messages))
        rows.append({"name": name, "messages": len(messages), "success_model": round(model, 5),
                     "success_measured": ok / len(messages), "ci_low": round(low, 5),
                     "ci_high": round(high, 5), "model_in_ci": low <= model <= high,
                     "model_feasible": model >= target,
                     "measured_feasible": ok / len(messages) >= target,
                     "verdict": verdict(model, low, high, target)})
    if not rows:
        sys.exit(f"HATA: {g.raw_dir} altında ölçüm yok.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    experiment.write_csv(args.out, rows)

    print(f"{len(rows)}/{len(g.configs)} yapılandırma ölçülmüş, karar eşiği %{100 * target:g}")
    for v in ("doğrulandı", "belirsiz", "UYUŞMUYOR"):
        print(f"  {v:<12}{sum(r['verdict'] == v for r in rows):>4}")
    print(f"Model değeri ölçümün %95 güven aralığında: {sum(r['model_in_ci'] for r in rows)}/{len(rows)}")
    different = [r for r in rows if r["model_feasible"] != r["measured_feasible"]]
    print(f"\nModelin kararı ile ölçülen oranın kararı farklı olanlar: {len(different)}")
    for r in different:
        print(f"  {r['name']:<36} model %{100 * r['success_model']:.2f}  ölçüm "
              f"%{100 * r['success_measured']:.2f} [{100 * r['ci_low']:.2f}, {100 * r['ci_high']:.2f}]"
              f"  {r['verdict']}")
    print(f"\nTablo: {args.out}")


if __name__ == "__main__":
    main()
