#!/usr/bin/env python3
"""Analitik seçicinin sensörde çalıştırılması (araştırma sorusu 3).

Kullanım: .venv/bin/python scripts/onboard_model.py      (~1 dakika; sudo gerekmez)
Ayarlar: configs/onboard.yaml

1. firmware/selector/model_data.h'yi cihaz ve senaryo ayarlarından üretir.
2. model.c'yi bilgisayar için derler ve 2016 durumun hepsinde Python seçicisiyle (results/selection.csv)
   karşılaştırır; her Monte Carlo örnek sayısı için.  -> results/onboard_agreement.csv
3. Cortex-M4 için derler, QEMU'da seçilen durumları çalıştırıp komut sayısını ölçer; cycle ve enerji
   tahminini tek imzalamanın pqm4 cycle'ıyla kıyaslar.  -> results/onboard_model.csv
"""

import csv
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from src import device, experiment, onboard, selector  # noqa: E402

BENCH = ROOT / "firmware" / "bench"
CFG = yaml.safe_load((ROOT / "configs" / "onboard.yaml").read_text())


def selection_rows() -> list[dict]:
    with (ROOT / "results" / "selection.csv").open(newline="") as f:
        return [r for r in csv.DictReader(f) if r["objective"] == "enerji"]


def condition(row: dict, scenarios: dict) -> dict:
    s = scenarios[row["scenario"]]
    return {"loss_pct": float(row["loss_pct"]), "delay_ms": float(row["delay_ms"]),
            "fragment": int(row["fragment_bytes"]), "interval_ms": s.interval_ms,
            "deadline_ms": s.deadline_ms, "ram_kb": int(row["ram_kb"]),
            "floor": int(row["nist_floor"])}


def agreement(host, cands, rows, scenarios) -> tuple[list[dict], dict]:
    """Her örnek sayısı için C ve Python seçimlerinin uyumu; ilk ayarda en çok MC gereken durum."""
    out, worst = [], None
    for runs, messages in CFG["samples"]:
        same, mc, samples, differ = 0, [], [], []
        for row in rows:
            index, count, _ = host.select(**condition(row, scenarios), runs=runs, messages=messages)
            got = (cands[index][0].algorithm, cands[index][0].name, cands[index][1]) if index >= 0 \
                else ("", "", 0)
            same += got == (row["algorithm"], row["implementation"], int(row["batch"] or 0))
            if got != (row["algorithm"], row["implementation"], int(row["batch"] or 0)):
                differ.append(row)
            mc.append(count.mc_runs)
            samples.append(count.samples)
            if [runs, messages] == CFG["samples"][0] and (worst is None or count.mc_runs > worst[1]):
                worst = (row, count.mc_runs)
        out.append({"runs": runs, "messages": messages, "cases": len(rows), "same": same,
                    "different": len(rows) - same, "analytic_candidates": len(cands),
                    "mc_candidates_mean": round(statistics.fmean(mc), 3), "mc_candidates_max": max(mc),
                    "mc_candidates_0": sum(m == 0 for m in mc), "mc_candidates_1": sum(m == 1 for m in mc),
                    "samples_mean": round(statistics.fmean(samples))})
        for row in differ[:5]:
            print(f"  fark ({runs}x{messages}): {row['scenario']} p={row['loss_pct']} D={row['delay_ms']} "
                  f"f={row['fragment_bytes']} taban={row['nist_floor']} RAM={row['ram_kb']}")
    return out, {k: worst[0][k] for k in ("scenario", "loss_pct", "delay_ms", "fragment_bytes",
                                         "nist_floor", "ram_kb")}


def cases_header(cases: dict, scenarios: dict) -> str:
    lines = ["/* scripts/onboard_model.py üretti; elle değiştirmeyin. */", '#include "model.h"',
             f"#define CALIBRATION_ITERATIONS {CFG['calibration_iterations']}u",
             "static const struct { const char *name; model_condition condition; } CASES[] = {"]
    for name, c in cases.items():
        s = scenarios[c["scenario"]]
        lines.append(f'    {{"{name}", {{{float(c["loss_pct"]) / 100!r}f, {float(c["delay_ms"])!r}f, '
                     f'{int(c["fragment_bytes"])}, {float(s.interval_ms)!r}f, {float(s.deadline_ms)!r}f, '
                     f'{int(c["ram_kb"])}, {int(c["nist_floor"])}}}}},')
    lines += ["};", "/* son satır: Monte Carlo yok, yalnızca analitik kısım ve sıralama */",
              "static const model_samples SAMPLES[] = {"
              + ", ".join(f"{{{r}, {m}}}" for r, m in CFG["samples"]) + ", {0, 0}};"]
    return "\n".join(lines) + "\n"


def run_qemu() -> list[str]:
    out = subprocess.run(["qemu-system-arm", "-M", "mps2-an386", "-nographic", "-semihosting",
                          "-icount", "shift=0,align=off,sleep=off",
                          "-kernel", BENCH / "build" / "onboard" / "onboard.elf"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600,
                         stdin=subprocess.DEVNULL)
    if out.returncode:
        raise RuntimeError(f"QEMU hata verdi: {out.stdout[-300:]}")
    return out.stdout.splitlines()


def code_size() -> dict:
    """model.o'nun flash ve statik RAM'i (arm-none-eabi-size) ve en derin stack (-fstack-usage)."""
    text, data, bss = map(int, subprocess.run(
        ["arm-none-eabi-size", BENCH / "build" / "onboard" / "model.o"], capture_output=True,
        text=True, check=True).stdout.splitlines()[1].split()[:3])
    stack = {m[0]: int(m[1]) for m in re.findall(r":(\w+)\s+(\d+)\s+\w+",
                                                 (BENCH / "build" / "onboard" / "model.su").read_text())}
    # model_select en üst fonksiyon; evaluate ve on_time ondan çağrılır (derleyici satır içine alabilir)
    return {"flash_bytes": text + data, "static_ram_bytes": data + bss,
            "stack_bytes": stack["model_select"] + max(stack.get("evaluate", 0), stack.get("on_time", 0))}


def main() -> None:
    settings = selector.load_settings()
    dev = device.load().without(settings.exclude)
    scenarios = {s.name: s for s in settings.scenarios}
    header = onboard.to_header(dev, settings)
    (ROOT / "firmware" / "selector" / "model_data.h").write_text(header)
    cands = onboard.candidates(dev, settings)

    with tempfile.TemporaryDirectory() as tmp:
        host = onboard.Host(onboard.build_host(header, Path(tmp)))
        rows = selection_rows()
        agree, worst = agreement(host, cands, rows, scenarios)
    experiment.write_csv(ROOT / "results" / "onboard_agreement.csv", agree)
    for a in agree:
        print(f"{a['runs']}x{a['messages']}: {a['same']}/{a['cases']} aynı seçim; MC yapılan aday "
              f"ort. {a['mc_candidates_mean']}, en çok {a['mc_candidates_max']}")

    cases = dict(CFG["cases"], en_kotu=worst)
    (BENCH / "onboard_cases.h").write_text(cases_header(cases, scenarios))
    subprocess.run(["make", "-s", "-C", BENCH, "onboard"], check=True)
    lines = run_qemu()
    calibration = next(line.split() for line in lines if line.startswith("KALIBRASYON"))
    per_tick = int(calibration[1]) / int(calibration[2])      # komut / tick
    sign = {(i.algorithm, i.name): i.sign_cycles for i in dev.implementations}
    labels = [f"{r}x{m}" for r, m in CFG["samples"]] + ["yalnız analitik"]   # sonuncusu: {0, 0}
    size = code_size()
    out = []
    for line in lines:
        if not line.startswith("DURUM"):
            continue
        _, name, j, choice, ticks, evaluated, mc_runs, samples = line.split()
        instructions = int(ticks) * per_tick
        index = int(choice) - 1
        row = {"case": name, **{k: cases[name][k] for k in ("scenario", "loss_pct", "delay_ms",
                                                          "fragment_bytes", "nist_floor", "ram_kb")},
               "samples": labels[int(j)],
               "choice": "-" if labels[int(j)] == "yalnız analitik" else
               f"{cands[index][0].algorithm} {cands[index][0].name} B={cands[index][1]}"
               if index >= 0 else "yok",
               "analytic_candidates": int(evaluated), "mc_candidates": int(mc_runs),
               "mc_samples": int(samples), "instructions": round(instructions)}
        for bound, cpi in zip(("low", "high"), CFG["cpi"]):
            row[f"cycles_{bound}"] = round(instructions * cpi)
            row[f"energy_uj_{bound}"] = round(instructions * cpi * dev.cycle_uj, 2)
        for alg, impl in CFG["compare"]:
            row[f"pct_of_{alg}_{impl}_sign"] = round(100 * row["cycles_high"] / sign[(alg, impl)], 3)
        out.append(row | size)
    # Birim maliyetler: aday başına analitik kısım, Monte Carlo örneği başına
    analytic = {r["case"]: r["instructions"] for r in out if r["samples"] == "yalnız analitik"}
    for r in out:
        r["instructions_per_candidate"] = round(analytic[r["case"]] / r["analytic_candidates"], 1)
        r["instructions_per_sample"] = (round((r["instructions"] - analytic[r["case"]]) / r["mc_samples"], 2)
                                        if r["mc_samples"] else "")
    experiment.write_csv(ROOT / "results" / "onboard_model.csv", out)
    print(f"kalibrasyon: {per_tick:.3f} komut/tick; model.o flash {size['flash_bytes']} B, "
          f"statik RAM {size['static_ram_bytes']} B, stack ~{size['stack_bytes']} B")
    for r in out:
        print(f"{r['case']:<12}{r['samples']:<16}{r['choice']:<28} MC {r['mc_candidates']:>2}  "
              f"komut {r['instructions']:>10,}  cycle {r['cycles_low']:,}-{r['cycles_high']:,}  "
              f"{r['energy_uj_low']}-{r['energy_uj_high']} µJ  "
              f"ML-DSA-44 imzanın %{r['pct_of_ML-DSA-44_m4f_sign']}")


if __name__ == "__main__":
    main()
