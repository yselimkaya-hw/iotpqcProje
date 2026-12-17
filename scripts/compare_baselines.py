#!/usr/bin/env python3
"""Araştırma sorusu 3a: model tabanlı seçici, sabit seçimlerden ve basit bir kuraldan ne kadar iyi?

Kullanım (sudo gerekmez): .venv/bin/python scripts/compare_baselines.py
Çıktılar:
    results/baseline_cases.csv     her durum ve yöntem: uygulanabilir mi, enerji, zamanında oranı
    results/baseline_summary.csv   taban x RAM x yöntem özeti

Bütün sayılar analitik modeldendir. Seçici aynı modelin en iyisini aldığı için enerjisi hiçbir
uygulanabilir yöntemden fazla olamaz; soru, farkın ne kadar olduğu ve sabit seçimin kaç durumda
kısıtları bozduğudur.
"""

import statistics
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import baselines, device, experiment, selector  # noqa: E402
from src.model import queueing  # noqa: E402

SELECTOR = "model tabanlı seçici"


def build_cases(dev, settings) -> list[dict]:
    fixed, rule = baselines.load()

    @cache
    def on_time(impl, batch, scenario, cond) -> float:
        """Deadline içinde teslim edilen okuma oranı. Kararsız kuyruk sınırsız büyür: 0 sayılır."""
        cfg, _, service = selector.model_inputs(impl, batch, scenario, cond, settings)
        if queueing.utilization(service.mean, batch, cfg.reading_interval_ms) >= 1:
            return 0.0
        services, delivered = queueing.sample_services(service, selector.SAMPLES, seed=0)
        return queueing.on_time_rate(services, delivered, batch, cfg.reading_interval_ms,
                                     scenario.deadline_ms)

    rows = []
    for sc in settings.scenarios:
        for cond in settings.conditions:
            opts = selector.candidates(dev, sc, cond, settings)
            for floor in settings.floors:
                for ram in settings.ram_budgets_kb:
                    best = selector.select(opts, settings, floor, ram)
                    choices = {**fixed, "kural tabanlı": baselines.rule_choice(
                        rule, dev, sc, cond, settings, floor, ram)}
                    methods = {SELECTOR: best} | {name: baselines.pick(opts, choice, ram)
                                                  for name, choice in choices.items()}
                    for name, c in methods.items():
                        failed = c.violations(settings, floor, ram) if c else ("seçenek yok",)
                        rows.append({
                            "scenario": sc.name, "loss_pct": cond.loss_pct,
                            "delay_ms": cond.delay_ms, "fragment_bytes": cond.fragment_bytes,
                            "nist_floor": floor, "ram_kb": ram, "method": name,
                            "algorithm": c.impl.algorithm if c else "",
                            "implementation": c.impl.name if c else "",
                            "batch": c.batch if c else "", "solvable": best is not None,
                            "feasible": not failed, "violations": " + ".join(failed),
                            "energy_uj": round(c.objective("enerji"), 1) if c else "",
                            "selector_energy_uj": round(best.objective("enerji"), 1) if best else "",
                            "on_time": round(on_time(c.impl, c.batch, sc, cond), 4) if c else "",
                        })
    return rows


def summarize(rows: list[dict], settings) -> list[dict]:
    """Yalnızca çözümü olan durumlar: hiçbir yöntemin başaramayacağı durum yönteme yazılmaz."""
    out = []
    for floor in settings.floors:
        for ram in settings.ram_budgets_kb:
            for method in dict.fromkeys(r["method"] for r in rows):
                g = [r for r in rows if r["solvable"] and (r["nist_floor"], r["ram_kb"], r["method"])
                     == (floor, ram, method)]
                ok = [r for r in g if r["feasible"]]
                saving = [100 * (1 - r["selector_energy_uj"] / r["energy_uj"]) for r in ok]

                def broken(kind):
                    return sum(kind in r["violations"] for r in g)

                out.append({
                    "nist_floor": floor, "ram_kb": ram, "method": method, "cases": len(g),
                    "feasible": len(ok), "infeasible": len(g) - len(ok),
                    "energy_saving_mean_pct": round(statistics.fmean(saving), 1) if ok else "",
                    "energy_saving_max_pct": round(max(saving), 1) if ok else "",
                    "broken_security": broken("güvenlik"), "broken_ram": broken("RAM"),
                    "broken_stability": broken("kararlılık"), "broken_success": broken("başarı"),
                    # Deadline'ı tutturamayan: kararsızlık ve teslim edilememe de dahil
                    "deadline_missed": sum(r["on_time"] < settings.min_on_time for r in g),
                    "late_or_lost_readings_pct": round(
                        100 * (1 - statistics.fmean(r["on_time"] for r in g)), 2),
                })
    return out


def main() -> None:
    dev, settings = device.load(), selector.load_settings()
    dev = dev.without(settings.exclude)
    rows = build_cases(dev, settings)
    summary = summarize(rows, settings)
    experiment.write_csv(ROOT / "results" / "baseline_cases.csv", rows)
    experiment.write_csv(ROOT / "results" / "baseline_summary.csv", summary)
    for floor in settings.floors:
        for ram in settings.ram_budgets_kb:
            print(f"\ntaban {floor}, RAM {ram} KB\n{'yöntem':<24}{'durum':>6}{'uygulanamaz':>12}"
                  f"{'tasarruf %':>11}{'en çok':>8}{'deadline tutmayan':>18}{'geç/kayıp okuma %':>19}")
            for r in summary:
                if (r["nist_floor"], r["ram_kb"]) == (floor, ram):
                    print(f"{r['method']:<24}{r['cases']:>6}{r['infeasible']:>12}"
                          f"{r['energy_saving_mean_pct']:>11}{r['energy_saving_max_pct']:>8}"
                          f"{r['deadline_missed']:>18}{r['late_or_lost_readings_pct']:>19}")


if __name__ == "__main__":
    main()
