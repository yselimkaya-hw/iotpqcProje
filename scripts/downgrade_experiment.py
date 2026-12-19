#!/usr/bin/env python3
"""Etkileşimsiz downgrade deneyi: demo bileşenleriyle gerçek ağ üzerinde, ekransız ve seed'li.

Kullanım:
  .venv/bin/python scripts/downgrade_experiment.py --dry-run          # koşul listesi ve süre tahmini
  .venv/bin/python scripts/downgrade_experiment.py                    # loopback modu (sudo gerekmez)
  sudo .venv/bin/python scripts/downgrade_experiment.py --mode netns --net-suffixes=-w0,-w1,-w2,-w3
      (önce her ek için: sudo NET_SUFFIX=-w0 scripts/net_up.sh ...)
  .venv/bin/python scripts/downgrade_experiment.py --report-only      # yalnızca tabloları yeniden üret
  ... --repeat                                                          # tekrarlı ölçüm (config: repeat)

Ayarlar: configs/downgrade_experiment.yaml (matris), configs/demo.yaml (bileşenler, zaman çizelgesi).
Her koşu 60 s saldırısız + 120 s saldırı + 120 s dönüş. Tamamlanmış koşular (ozet.json var) atlanır,
yarıda kalan deney kaldığı yerden sürer.

Ölçülenler (saldırı penceresinde; src/demo.py, summarize):
  below_floor_pct  kategori 1 ile imzalanan okuma oranı (saldırısız seçim kategori 2'dir)
  energy_ratio     okuma başına enerji / aynı koşunun saldırısız evresindeki
  lost_pct         teslim edilemeyen okuma;  late_pct  teslim edilen ama deadline'ı kaçıran okuma
  recovery_s       saldırı bittikten sonra saldırısız optimuma kalıcı dönüş süresi
  gateway_*, attacker_*, forged_acks_rejected   protokol saldırıları ve reddedilmeleri
Karşılaştırma: aynı ayarlarla ağsız ön benzetim (scripts/simulate_adaptive.py), koşul başına 20 seed.

Çıktılar: results/downgrade_experiment_<mod>.csv, results/downgrade_vs_simulation_<mod>.csv,
ham koşular results/downgrade_<mod>/<koşul>/ (git'e girmez).

Tekrarlı ölçüm (--repeat): config'teki "repeat" koşulları x seed'ler. Çıktılar:
results/downgrade_repeat_<mod>.csv (koşu başına), results/downgrade_repeat_comparison.csv (koşul başına
netns / loopback / benzetim, ortalama ve standart sapma), ham koşular results/downgrade_<mod>_tekrar/.
"""

import argparse
import csv
import itertools
import json
import os
import queue
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from scripts import demo as runner  # noqa: E402
from src import demo  # noqa: E402
from src.adaptive import Hysteresis  # noqa: E402

CONFIG = ROOT / "configs" / "downgrade_experiment.yaml"
STARTUP_S = runner.STARTUP_S + 2       # anahtar üretimi ve süreçlerin kapanması dahil


def write_csv(path: Path, rows: list[dict]) -> None:
    """Satırları CSV'ye yazar; sütunlar bütün satırların anahtarlarının birleşimi (ilk görülme sırasıyla)."""
    fields = list(dict.fromkeys(k for r in rows for k in r))
    # Önce geçici dosyaya yazılıp yerine konur: eski dosya başka kullanıcıya (sudo ile root'a) ait olsa da
    # klasör yazılabilirse üzerine yazılabilir.
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)
    runner.give_back(path)        # sudo ile çalışıldıysa dosya çağıran kullanıcıya geçer


def conditions(exp: dict) -> list[dict]:
    """Matris (saldırı x taban x sınır x histerezis) ve protokol saldırısı koşuları; her birine seed."""
    m = exp["matrix"]
    out = [{"attack": a, "floor": f, "cap_multiple": c, "hysteresis": h, "buffers": None}
           for a, f, c, h in itertools.product(m["attack"], m["floor"], m["cap_multiple"], m["hysteresis"])]
    out += [{"floor": 1, "cap_multiple": 5, "hysteresis": True, "buffers": None, **p} for p in exp["protocol"]]
    for i, c in enumerate(out):
        c["seed"] = exp["seed"] + i
        c["id"] = (f"{c['attack']}_taban{c['floor']}_sinir{c['cap_multiple'] or 'yok'}_"
                   f"hist{'acik' if c['hysteresis'] else 'kapali'}" + (f"_tampon{c['buffers']}" if c["buffers"] else ""))
    return out


def repeat_conditions(exp: dict) -> list[dict]:
    """Tekrarlı ölçüm: "repeat" bloğundaki saldırı ve tabanlar için matrisin bütün sınır x histerezis
    bileşimleri, her seed ile ayrı koşu. Kimlik: ana deneydeki kimlik + _s<seed>."""
    r = exp["repeat"]
    base = [c for c in conditions(exp)
            if c["buffers"] is None and c["attack"] in r["attack"] and c["floor"] in r["floor"]]
    return [{**c, "seed": s, "id": f"{c['id']}_s{s}", "condition": c["id"]} for c in base for s in r["seeds"]]


def rerun_conditions(exp: dict, ids: list[str], copies: int) -> list[dict]:
    """Ana deneydeki koşuların, aynı seed'le yeniden koşusu. Kimlik: koşul + _k<kopya>."""
    by_id = {c["id"]: c for c in conditions(exp)}
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise SystemExit(f"bilinmeyen koşul: {', '.join(unknown)}")
    return [{**by_id[i], "id": f"{i}_k{k + 1}", "condition": i} for i in ids for k in range(copies)]


def mean_sd(values: list[float]) -> tuple[float, float]:
    return statistics.fmean(values), (statistics.stdev(values) if len(values) > 1 else 0.0)


def repeat_report(cfg: dict, exp: dict) -> list[dict]:
    """Koşul başına netns, loopback (tekrarlar) ve benzetim; ortalama ± standart sapma. Ana deneydeki
    tek koşunun değeri de yanına yazılır."""
    runs = {}
    for mode in ("netns", "loopback"):
        path = ROOT / "results" / f"downgrade_repeat_{mode}.csv"
        if path.exists():
            runs[mode] = list(csv.DictReader(open(path)))
    single = {}
    for mode in ("netns", "loopback"):
        path = ROOT / "results" / f"downgrade_experiment_{mode}.csv"
        if path.exists():
            single[mode] = {r["id"]: r for r in csv.DictReader(open(path))}
    base = sorted({c["condition"] for c in repeat_conditions(exp)})
    matrix = [c for c in conditions(exp) if c["id"] in base]
    simulated = simulate(cfg, exp, matrix)
    rows = []
    for cond in base:
        row = {"condition": cond}
        for k in METRICS:
            for mode, mine in runs.items():
                values = [float(r[k]) for r in mine if r["condition"] == cond and r[k] not in ("", None)]
                if values:
                    m, sd = mean_sd(values)
                    row[f"{k}_{mode}_n"] = len(values)
                    row[f"{k}_{mode}"], row[f"{k}_{mode}_sd"] = round(m, 2), round(sd, 2)
            for mode, table in single.items():
                if cond in table and table[cond].get(k):
                    row[f"{k}_{mode}_tek_kosu"] = float(table[cond][k])
            m, sd = simulated[cond][k]
            row[f"{k}_benzetim"], row[f"{k}_benzetim_sd"] = round(m, 2), round(sd, 2)
        # Payda kontrolü: ölçümde oranın paydası aynı koşunun saldırısız evresidir (ilk 60 s), benzetimde
        # saldırısız bir koşunun aynı penceresi. Ortak payda olarak benzetimin saldırısız enerjisi alınır.
        calm_sim = simulated[cond]["energy_calm_mj"][0]
        row["energy_calm_mj_benzetim"] = round(calm_sim, 3)
        row["energy_attack_mj_benzetim"] = round(simulated[cond]["energy_attack_mj"][0], 3)
        for mode, mine in runs.items():
            own = [r for r in mine if r["condition"] == cond]
            if not own:
                continue
            normal = [float(r["energy_normal_mj"]) for r in own]
            attack = [float(r["energy_attack_mj"]) for r in own]
            common = [a / calm_sim for a in attack]
            for name, values in (("energy_normal_mj", normal), ("energy_attack_mj", attack),
                                 ("energy_ratio_ortak_payda", common)):
                m, sd = mean_sd(values)
                row[f"{name}_{mode}"], row[f"{name}_{mode}_sd"] = round(m, 3), round(sd, 3)
        rows.append(row)
    return rows


def run_all(todo: list[dict], out_dir: Path, mode: str, slots: list) -> None:
    """Koşuları paralel yürütür. slots: her işçinin (port kaydırması, namespace eki)."""
    free = queue.Queue()
    for slot in slots:
        free.put(slot)

    def one(c: dict) -> None:
        offset, suffix = free.get()
        try:
            r = runner.launch(out_dir / c["id"], c["attack"], c["floor"], c["cap_multiple"], c["hysteresis"],
                              c["seed"], offset, buffers=c["buffers"], mode=mode, net_suffix=suffix)
            while not r.finished():
                time.sleep(1)
            s = runner.finish(r)
            print(f"  bitti: {c['id']}  taban altı %{s['below_floor_pct']}, enerji {s['energy_ratio']}x, "
                  f"kayıp %{s['lost_pct']}, geç %{s['late_pct']}", flush=True)
        finally:
            free.put((offset, suffix))

    with ThreadPoolExecutor(len(slots)) as pool:
        for future in [pool.submit(one, c) for c in todo]:
            future.result()


# --- ağsız ön benzetim, aynı ayarlarla ---

def simulation_config(cfg: dict, runs: int, seed: int) -> dict:
    """configs/demo.yaml -> simulate_adaptive'in beklediği (adaptive.yaml biçimindeki) ayarlar."""
    t = cfg["timeline_s"]
    return {"seed": seed, "runs": runs, "scenario": cfg["scenario"], "delay_ms": cfg["delay_ms"],
            "fragment_bytes": cfg["fragment_bytes"], "ram_kb": cfg["ram_kb"],
            "duration_s": t["normal"] + t["attack"] + t["recovery"],
            "attack_s": [t["normal"], t["normal"] + t["attack"]], "base_loss_pct": cfg["base_loss_pct"],
            "estimator": cfg["estimator"], "hysteresis": cfg["hysteresis"], "attacks": cfg["attacks"]}


def simulate(cfg: dict, exp: dict, matrix: list[dict]) -> dict[str, dict]:
    """Her matris koşulu için benzetimin ortalaması ve standart sapması."""
    from scripts import simulate_adaptive as sim
    sim_cfg = simulation_config(cfg, exp["simulation_runs"], exp["seed"])
    sim.configure(sim_cfg)
    out = {}
    for c in matrix:
        h = Hysteresis(**cfg["hysteresis"]) if c["hysteresis"] else Hysteresis()
        policy = (c["floor"], h) if c["cap_multiple"] is None else (c["floor"], h, c["cap_multiple"])
        runs = []
        for i in range(sim_cfg["runs"]):
            seed = sim_cfg["seed"] + i
            attacked, _ = sim.simulate(cfg["attacks"][c["attack"]], policy, seed)
            calm, _ = sim.simulate({}, policy, seed)
            runs.append({"below_floor_pct": attacked["category1_pct"],
                         "energy_ratio": attacked["energy_mj"] / calm["energy_mj"],
                         "lost_pct": attacked["lost_pct"],
                         "late_pct": attacked["late_pct"] - attacked["lost_pct"],   # yalnızca geç
                         "recovery_s": attacked["recovery_s"],
                         # mutlak değerler (okuma başına, mJ): oranı ortak paydayla kıyaslamak için
                         "energy_attack_mj": attacked["energy_mj"], "energy_calm_mj": calm["energy_mj"]})
        out[c["id"]] = {k: (statistics.fmean(r[k] for r in runs), statistics.stdev(r[k] for r in runs))
                        for k in runs[0]}
    return out


METRICS = ["below_floor_pct", "energy_ratio", "lost_pct", "late_pct", "recovery_s"]


def compare(measured: list[dict], simulated: dict[str, dict]) -> list[dict]:
    """Ölçüm ve benzetim yan yana. 'fark': ölçüm benzetim ortalamasından 2 standart sapmadan fazla uzak
    (sapma çok küçükse en az 1 puan / 0,1 kat / 5 s). Dönüş süreleri tanımca biraz farklıdır: benzetimde
    ilk seçimden son ayrılış, ölçümde saldırısız optimuma kalıcı dönüş."""
    floor_of = {"below_floor_pct": 1.0, "energy_ratio": 0.1, "lost_pct": 1.0, "late_pct": 1.0, "recovery_s": 5.0}
    rows = []
    for m in measured:
        if m["id"] not in simulated:
            continue
        row = {k: m[k] for k in ("id", "attack", "floor", "cap_multiple", "hysteresis")}
        flags = []
        for k in METRICS:
            mean, sd = simulated[m["id"]][k]
            row[f"{k}_olcum"] = m[k]
            row[f"{k}_benzetim"] = round(mean, 2)
            row[f"{k}_benzetim_sd"] = round(sd, 2)
            if m[k] is not None and abs(m[k] - mean) > max(2 * sd, floor_of[k]):
                flags.append(k)
        row["fark"] = ";".join(flags)
        rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["loopback", "netns"], default="loopback")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--net-suffixes", default="", help="netns: virgülle ayrılmış ekler, işçi başına bir çift")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--repeat", action="store_true", help="tekrarlı ölçüm (config: repeat)")
    parser.add_argument("--rerun", default="", help="ana deneyden virgülle ayrılmış koşullar, aynı seed'le")
    parser.add_argument("--copies", type=int, default=2, help="--rerun: koşul başına kopya")
    args = parser.parse_args()
    exp = yaml.safe_load(CONFIG.read_text())
    cfg = demo.load_config()
    suffix = "_tekrar" if args.repeat else "_yeniden" if args.rerun else ""
    out_dir = ROOT / "results" / f"downgrade_{args.mode}{suffix}"
    if args.rerun:
        all_conditions = rerun_conditions(exp, args.rerun.split(","), args.copies)
    else:
        all_conditions = repeat_conditions(exp) if args.repeat else conditions(exp)
    todo = [c for c in all_conditions if not (out_dir / c["id"] / "ozet.json").exists()]

    if args.mode == "netns":
        suffixes = args.net_suffixes.split(",") if args.net_suffixes else [""]
        slots = [(10 * (i + 1), s) for i, s in enumerate(suffixes)]
    else:
        slots = [(10 * (i + 1), "") for i in range(args.workers or exp["workers"])]
    per_run = sum(cfg["timeline_s"].values()) + STARTUP_S
    rounds = -(-len(todo) // len(slots))
    print(f"{len(all_conditions)} koşul, {len(todo)} bekliyor; {len(slots)} paralel; tahmini süre "
          f"{rounds * per_run / 60:.0f} dakika (sırayla {len(todo) * per_run / 60:.0f} dakika)")
    if args.dry_run:
        for c in todo:
            print("  ", c["id"])
        return
    if todo and not args.report_only:
        run_all(todo, out_dir, args.mode, slots)

    measured = []
    for c in all_conditions:
        path = out_dir / c["id"] / "ozet.json"
        if path.exists():
            extra = {"condition": c["condition"]} if (args.repeat or args.rerun) else {}
            measured.append({"id": c["id"], **extra, **json.loads(path.read_text())})
    if args.rerun:
        write_csv(ROOT / "results" / f"downgrade_rerun_{args.mode}.csv", measured)
        first = {r["id"]: r for r in csv.DictReader(open(ROOT / "results" / f"downgrade_experiment_{args.mode}.csv"))}
        for m in measured:
            f = first[m["condition"]]
            print(f"{m['id']:<44} taban altı %{m['below_floor_pct']} (ilk koşu %{f['below_floor_pct']}), "
                  f"enerji {m['energy_ratio']}x ({f['energy_ratio']}x), değişim {m['changes']} ({f['changes']}), "
                  f"gecikme en çok {m['relay_lag_max_ms']} ms ({f['relay_lag_max_ms']} ms)")
        if args.mode == "netns":
            runner.give_back(out_dir)
        return
    if args.repeat:
        if measured:
            write_csv(ROOT / "results" / f"downgrade_repeat_{args.mode}.csv", measured)
        print("Benzetim (ağsız, aynı ayarlar) hesaplanıyor...")
        rows = repeat_report(cfg, exp)
        write_csv(ROOT / "results" / "downgrade_repeat_comparison.csv", rows)
        for r in rows:
            print(r["condition"])
            for k in METRICS:
                cells = [f"{mode} {r[f'{k}_{mode}']}±{r[f'{k}_{mode}_sd']} (n={r[f'{k}_{mode}_n']})"
                         for mode in ("netns", "loopback") if f"{k}_{mode}" in r]
                print(f"  {k:<16}" + "  ".join(cells) + f"  benzetim {r[f'{k}_benzetim']}±{r[f'{k}_benzetim_sd']}")
        if args.mode == "netns":
            runner.give_back(out_dir)
        return
    write_csv(ROOT / "results" / f"downgrade_experiment_{args.mode}.csv", measured)
    print("Benzetim (ağsız, aynı ayarlar) hesaplanıyor...")
    matrix = [c for c in all_conditions if c["buffers"] is None and c["attack"] in exp["matrix"]["attack"]]
    rows = compare(measured, simulate(cfg, exp, matrix))
    write_csv(ROOT / "results" / f"downgrade_vs_simulation_{args.mode}.csv", rows)
    print(f"{'koşul':<44}{'taban altı %':>14}{'enerji x':>12}{'kayıp %':>12}{'geç %':>12}{'dönüş s':>12}  fark")
    for r in rows:
        cells = "".join(f"{r[k + '_olcum']!s:>6}/{r[k + '_benzetim']:<6}" for k in METRICS)
        print(f"{r['id']:<44}{cells}  {r['fark']}")
    print("(ölçüm/benzetim ortalaması)")
    if args.mode == "netns":
        runner.give_back(out_dir)


if __name__ == "__main__":
    main()
