#!/usr/bin/env python3
"""Araştırma sorusu 3b: küçük karar ağacını eğitir, görülmemiş koşullarda sınar, C'ye çevirir.

Kullanım (sudo gerekmez): .venv/bin/python scripts/train_tree.py
Ayarlar: configs/ml.yaml

Çıktılar:
    results/tree_evaluation.csv           yöntem x taban: doğruluk, regret, kısıt ihlali
    results/figures/paper/{tr,en}/fig6_tree.pdf   taban 1 ağacı
    firmware/selector/tree_data.h         üç tabanın ağaç tabloları

Etiketler analitik modelin seçimidir: ağaç öğretmeninden iyi olamaz. Soru, modeli çalıştırmadan
(kuyruk benzetimi sensör için pahalıdır) ona ne kadar yaklaşıldığıdır.
"""

import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from src import baselines, device, experiment, protocol, selector, tree  # noqa: E402
from src.plotting import ALGORITHM_COLOR, INK, NONE_COLOR, WIDTH, plt, save  # noqa: E402
from src.selector import Condition  # noqa: E402

SETTINGS = selector.load_settings()
DEV = device.load().without(SETTINGS.exclude)
FIXED, RULE = baselines.load()

TEXT = {"tr": {"yes": "evet", "no": "hayır", tree.NONE: "seçenek\nyok"},
        "en": {"yes": "yes", "no": "no", tree.NONE: "no\noption"}}


# --- veri ---

def random_conditions(cfg: dict, count: int, rng) -> list[tuple]:
    """Her senaryo için aralıklardan eşit olasılıkla çekilen ağ koşulları."""
    r = cfg["ranges"]
    return [(sc, Condition(round(float(rng.uniform(*r["loss_pct"])), 2),
                           int(rng.integers(r["delay_ms"][0], r["delay_ms"][1] + 1)),
                           int(rng.integers(r["fragment_bytes"][0], r["fragment_bytes"][1] + 1))))
            for sc in SETTINGS.scenarios for _ in range(count)]


def solve(case: tuple) -> list[dict]:
    """Bir koşul için bütün adaylar ve her (taban, RAM) çiftinde modelin seçimi."""
    sc, cond = case
    options = selector.candidates(DEV, sc, cond, SETTINGS)
    return [{"scenario": sc, "cond": cond, "floor": floor, "ram": ram, "options": options,
             "best": selector.select(options, SETTINGS, floor, ram)}
            for floor in SETTINGS.floors for ram in SETTINGS.ram_budgets_kb]


def build(cases: list[tuple]) -> list[dict]:
    with ProcessPoolExecutor() as pool:
        return [row for rows in pool.map(solve, cases, chunksize=20) for row in rows]


def xy(rows: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    return (np.array([tree.features(r["scenario"], r["cond"], r["ram"]) for r in rows]),
            np.array([tree.label(r["best"]) for r in rows]))


# --- değerlendirme ---

def evaluate(rows: list[dict], predictions: list[str]) -> dict:
    """Doğruluk, enerji regret'i ve kısıt ihlali.

    regret = (seçilenin enerjisi / modelin seçiminin enerjisi) - 1; yalnızca seçilen çift
    uygulanabilirse tanımlıdır. Uygulanamayan seçim ucuz görünse bile kazanç sayılmaz.
    """
    correct = correct_solvable = broken = broken_ram = gave_up = useless = 0
    regrets, solvable = [], sum(r["best"] is not None for r in rows)
    for r, text in zip(rows, predictions):
        hit = text == tree.label(r["best"])
        correct += hit
        choice = tree.parse(text)
        if r["best"] is None:
            useless += choice is not None       # çözüm yokken yine de bir çift önerdi
            continue
        correct_solvable += hit
        if choice is None:
            gave_up += 1                        # çözüm varken "yok" dedi
            continue
        c = baselines.pick(r["options"], choice, r["ram"])
        failed = c.violations(SETTINGS, r["floor"], r["ram"])
        if failed:
            broken += 1
            broken_ram += "RAM" in failed
        else:
            regrets.append(100 * (c.objective("enerji") / r["best"].objective("enerji") - 1))
    return {"cases": len(rows), "solvable": solvable,
            "accuracy_pct": round(100 * correct / len(rows), 1),
            "accuracy_solvable_pct": round(100 * correct_solvable / solvable, 1),
            "regret_mean_pct": round(statistics.fmean(regrets), 2) if regrets else "",
            "regret_p95_pct": round(float(np.quantile(regrets, 0.95)), 1) if regrets else "",
            "regret_max_pct": round(max(regrets), 1) if regrets else "",
            "broken_pct_of_solvable": round(100 * broken / solvable, 1),
            "broken_ram_pct_of_solvable": round(100 * broken_ram / solvable, 1),
            "gave_up_pct_of_solvable": round(100 * gave_up / solvable, 1),
            "useless_pct_of_unsolvable": round(100 * useless / (len(rows) - solvable), 1)}


def fit_predict(train: list[dict], test: list[dict], depth: int, cfg: dict, only_solvable=False):
    """only_solvable: "yok" etiketli koşullar eğitime girmez; ağaç hep bir çift önerir."""
    x, y = xy([r for r in train if r["best"]] if only_solvable else train)
    model = tree.train(x, y, depth, cfg["min_samples_leaf"], cfg["seed"])
    table = tree.to_table(model, depth)
    x_test, _ = xy(test)
    predictions = [table.predict(row) for row in x_test]
    assert predictions == list(model.predict(x_test)), "tam sayı tablo ağaçla aynı değil"
    return model, table, predictions


def failure_rate(train: list[dict], depth: int, cfg: dict, only_solvable: bool) -> float:
    """Doğrulama kümesinde, çözümü olan koşullarda yanlış karar oranı: kısıt ihlali + vazgeçme.

    Doğrulama kümesi eğitim verisinin her 4. koşuludur; test kümesi seçimde hiç kullanılmaz.
    """
    conditions = list(dict.fromkeys((r["scenario"], r["cond"]) for r in train))
    held_out = set(conditions[::4])
    fit = [r for r in train if (r["scenario"], r["cond"]) not in held_out]
    check = [r for r in train if (r["scenario"], r["cond"]) in held_out]
    e = evaluate(check, fit_predict(fit, check, depth, cfg, only_solvable)[2])
    return e["broken_pct_of_solvable"] + e["gave_up_pct_of_solvable"]


# --- şekil ---

def draw_tree(table: tree.Table, path: Path, t: dict) -> None:
    """Tam ikili ağaç tablosunu çizer; doldurma düğümleri ve boş dallar gösterilmez."""
    show = {0: ("p", lambda v: f"{v / 100:g}%"), 1: ("D", lambda v: f"{v} ms"),
            2: ("f", lambda v: f"{v} B"), 3: ("$T_s$", lambda v: f"{v / 1000:g} s"),
            4: ("RAM", lambda v: f"{v} KB")}
    inner = len(table.nodes)
    # Yapraklar soldan sağa sıralanır; iç düğüm, çocuklarının ortasına konur
    place, order = {}, []

    def children(i):
        if i >= inner:
            return []
        if table.nodes[i][1] == tree.ALWAYS:
            return children(2 * i + 1) or [2 * i + 1]   # doldurma: tek çocuğa atla
        return [2 * i + 1, 2 * i + 2]

    def leaf_below(i):
        while i < inner and table.nodes[i][1] == tree.ALWAYS:
            i = 2 * i + 1
        return i

    def put(i, depth):
        i = leaf_below(i)
        if i >= inner:
            place[i] = (len(order), -depth)
            order.append(i)
            return i
        kids = [put(2 * i + 1, depth + 1), put(2 * i + 2, depth + 1)]
        place[i] = ((place[kids[0]][0] + place[kids[1]][0]) / 2, -depth)
        edges.extend((i, k, side) for k, side in zip(kids, ("yes", "no")))
        return i

    edges = []
    root = put(0, 0)
    fig, ax = plt.subplots(figsize=(WIDTH, 3.4), layout="constrained")
    for a, b, side in edges:
        (xa, ya), (xb, yb) = place[a], place[b]
        ax.plot([xa, xb], [ya, yb], color="#c2c2c2", lw=0.8, zorder=1)
        if a == root:
            ax.annotate(t[side], ((xa + xb) / 2, (ya + yb) / 2), ha="center", va="bottom",
                        xytext=(0, 4), textcoords="offset points", fontsize=7)
    for i, (x, y) in place.items():
        if i < inner:
            name, fmt = show[table.nodes[i][0]]
            text, face, ink = f"{name} ≤ {fmt(table.nodes[i][1])}", "white", INK
        else:
            choice = tree.parse(table.leaves[i - inner])
            text = (f"{choice[0].replace('-padded-512', '')}\nB = {choice[1]}" if choice
                    else t[tree.NONE])
            face, ink = (ALGORITHM_COLOR[choice[0]], "white") if choice else (NONE_COLOR, INK)
        ax.text(x, y, text, ha="center", va="center", fontsize=5.7, color=ink, zorder=3,
                bbox={"boxstyle": "round,pad=0.25", "fc": face, "ec": "#c2c2c2", "lw": 0.6})
    ax.set(xlim=(-0.6, len(order) - 0.4), ylim=(min(y for _, y in place.values()) - 0.4, 0.4))
    ax.axis("off")
    save(fig, path)


# --- boyut ---

def firmware_bytes() -> dict | None:
    """select.c'nin Cortex-M4 için derlenmiş boyutu (üç tabanın tablosu dahil)."""
    if not shutil.which("arm-none-eabi-gcc"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "select.o"
        subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m4", "-mthumb", "-Os", "-ffreestanding",
                        "-Wall", "-Werror",
                        "-c", ROOT / "firmware/selector/select.c", "-o", obj], check=True)
        out = subprocess.run(["arm-none-eabi-size", "-A", obj], check=True, capture_output=True,
                             text=True).stdout
    sizes = {p[0]: int(p[1]) for p in map(str.split, out.splitlines()) if len(p) == 3 and p[1].isdigit()}
    return {"code": sizes.get(".text", 0), "tables": sum(v for k, v in sizes.items()
                                                         if k.startswith(".rodata")),
            "ram": sizes.get(".data", 0) + sizes.get(".bss", 0)}


def main() -> None:
    cfg = yaml.safe_load((ROOT / "configs" / "ml.yaml").read_text())
    rng = np.random.default_rng(cfg["seed"])
    train = build(random_conditions(cfg, cfg["train_conditions"], rng))
    test = build(random_conditions(cfg, cfg["test_conditions"], rng))
    grid = build([(sc, cond) for sc in SETTINGS.scenarios for cond in SETTINGS.conditions])
    depth = cfg["max_depth"]
    results, tables = [], {}
    for floor in SETTINGS.floors:
        tr, te, gr = ([r for r in rows if r["floor"] == floor] for rows in (train, test, grid))

        def add(name, test_rows, predictions):
            results.append({"nist_floor": floor, "method": name, **evaluate(test_rows, predictions)})

        add("model tabanlı seçici (öğretmen)", te, [tree.label(r["best"]) for r in te])
        rates = {only: failure_rate(tr, depth, cfg, only) for only in (False, True)}
        only = min(rates, key=rates.get)
        print(f"taban {floor}: doğrulamada ihlal + vazgeçme: bütün koşullarla %{rates[False]:.1f}, "
              f"yalnızca çözümlülerle %{rates[True]:.1f}")
        for variant, title in [(False, "bütün koşullar"), (True, "çözümlü koşullar")]:
            for d in range(1, depth + 1):
                _, table, predictions = fit_predict(tr, te, d, cfg, variant)
                add(f"ağaç ({title}), derinlik {d}", te, predictions)
            if variant == only:
                tables[floor] = table
                results[-1]["method"] += " [SEÇİLEN]"
        add("seçilen tür, yalnızca ızgarayla eğitim", te, fit_predict(gr, te, depth, cfg, only)[2])
        for sc in SETTINGS.scenarios:   # hiç görülmemiş okuma aralığı
            unseen = [r for r in te if r["scenario"] == sc]
            add(f"seçilen tür, {sc.name} senaryosu eğitimde yok", unseen,
                fit_predict([r for r in tr if r["scenario"] != sc], unseen, depth, cfg, only)[2])
        add("kural tabanlı", te, ["{} B={}".format(*baselines.rule_choice(
            RULE, DEV, r["scenario"], r["cond"], SETTINGS, floor, r["ram"])) for r in te])
        for name, choice in FIXED.items():
            add(name, te, ["{} B={}".format(*choice)] * len(te))
        common = Counter(tree.label(r["best"]) for r in tr).most_common(1)[0][0]
        add(f"en sık etiket ({common})", te, [common] * len(te))

    experiment.write_csv(ROOT / "results" / "tree_evaluation.csv", results)
    header = ROOT / "firmware" / "selector" / "tree_data.h"
    header.write_text(tree.to_header(tables, protocol.ALG_IDS))
    for lang, t in TEXT.items():
        draw_tree(tables[1], ROOT / f"results/figures/paper/{lang}/fig6_tree.pdf", t)

    for floor in SETTINGS.floors:
        print(f"\ntaban {floor}: {'':<46}{'doğru %':>8}{'(çözümlü)':>10}{'regret %':>9}{'p95':>7}"
              f"{'en çok':>8}{'ihlal %':>8}{'(RAM)':>7}{'vazgeçti %':>11}{'boşuna %':>9}")
        for r in results:
            if r["nist_floor"] == floor:
                print(f"  {r['method']:<54}" + "".join(f"{r[k]:>{w}}" for k, w in [
                    ("accuracy_pct", 8), ("accuracy_solvable_pct", 10), ("regret_mean_pct", 9),
                    ("regret_p95_pct", 7), ("regret_max_pct", 8), ("broken_pct_of_solvable", 8), ("broken_ram_pct_of_solvable", 7),
                    ("gave_up_pct_of_solvable", 11), ("useless_pct_of_unsolvable", 9)]))
        print(f"  ağaç tablosu: {tables[floor].data_bytes} byte; düğümler: "
              + ", ".join(f"{tree.FEATURES[f]}<={t}" for f, t in tables[floor].nodes
                          if t != tree.ALWAYS))
    size = firmware_bytes()
    print(f"\nCortex-M4 derlemesi (üç taban birlikte): {size}" if size else "\narm gcc yok; boyut atlandı")


if __name__ == "__main__":
    main()
