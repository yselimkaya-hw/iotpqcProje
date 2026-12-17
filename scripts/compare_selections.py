#!/usr/bin/env python3
"""İki seçici raporunu karşılaştırır: hangi koşulda seçim değişti? (sudo gerekmez)

Kullanım: .venv/bin/python scripts/compare_selections.py ONCE.csv SONRA.csv [--out fark.csv]
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import experiment  # noqa: E402

KEY = ["scenario", "loss_pct", "delay_ms", "fragment_bytes", "nist_floor", "ram_kb"]


def load(path: Path, objective: str) -> dict:
    return {tuple(r[k] for k in KEY): r for r in experiment.read_csv(path)
            if r["objective"] == objective}


def choice(row: dict) -> str:
    """Okunur seçim: algoritma, uygulama ve B."""
    if not row["algorithm"]:
        return "uygun seçenek yok"
    return f"{row['algorithm']} ({row['implementation']}) B={row['batch']}"


def compare(before: dict, after: dict) -> list[dict]:
    rows = []
    for key, old in before.items():
        new = after[key]
        if choice(old) != choice(new):
            both = old["energy_uj"] and new["energy_uj"]
            rows.append({**dict(zip(KEY, key)), "before": choice(old), "after": choice(new),
                         "energy_before_uj": old["energy_uj"], "energy_after_uj": new["energy_uj"],
                         "energy_change_pct": round(100 * (float(new["energy_uj"])
                                                           / float(old["energy_uj"]) - 1), 1)
                         if both else ""})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="İki seçici raporunu karşılaştırır")
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--objective", default="enerji")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    before, after = load(args.before, args.objective), load(args.after, args.objective)
    rows = compare(before, after)
    print(f"Hedef {args.objective}: {len(rows)}/{len(before)} koşulda seçim değişti")
    for (old, new), count in Counter((r["before"], r["after"]) for r in rows).most_common():
        print(f"  {count:>4}  {old:<34} -> {new}")
    if args.out and rows:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        experiment.write_csv(args.out, rows)


if __name__ == "__main__":
    main()
