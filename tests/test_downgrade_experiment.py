"""scripts/downgrade_experiment.py: koşul matrisi, benzetim ayarları ve karşılaştırma."""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import downgrade_experiment as D  # noqa: E402
from src import demo  # noqa: E402


def experiment_config() -> dict:
    return yaml.safe_load(D.CONFIG.read_text())


def test_matrix_size_ids_and_seeds():
    exp = experiment_config()
    c = D.conditions(exp)
    m = exp["matrix"]
    n_matrix = len(m["attack"]) * len(m["floor"]) * len(m["cap_multiple"]) * len(m["hysteresis"])
    assert len(c) == n_matrix + len(exp["protocol"])
    assert len({x["id"] for x in c}) == len(c)              # her koşulun klasörü ayrı
    assert [x["seed"] for x in c] == list(range(exp["seed"], exp["seed"] + len(c)))
    assert D.conditions(exp) == c                           # tekrarlanabilir sıra


def test_simulation_config_uses_demo_timeline():
    cfg = demo.load_config()
    s = D.simulation_config(cfg, runs=3, seed=1)
    t = cfg["timeline_s"]
    assert s["duration_s"] == sum(t.values())
    assert s["attack_s"] == [t["normal"], t["normal"] + t["attack"]]
    assert s["base_loss_pct"] == cfg["base_loss_pct"] and s["scenario"] == cfg["scenario"]


def test_compare_flags_only_large_deviations():
    measured = [{"id": "a", "attack": "surekli", "floor": 1, "cap_multiple": None, "hysteresis": False,
                 "below_floor_pct": 80.0, "energy_ratio": 1.8, "lost_pct": 0.0, "late_pct": 9.0,
                 "recovery_s": None},
                {"id": "yok", "attack": "x"}]                # benzetimi olmayan koşu atlanır
    simulated = {"a": {"below_floor_pct": (85.0, 4.0), "energy_ratio": (1.85, 0.05), "lost_pct": (0.3, 0.2),
                       "late_pct": (2.0, 0.5), "recovery_s": (30.0, 5.0)}}
    rows = D.compare(measured, simulated)
    assert len(rows) == 1
    assert rows[0]["fark"] == "late_pct"                    # yalnızca 7 puanlık geç kalma farkı
    assert rows[0]["below_floor_pct_benzetim"] == 85.0


def test_write_csv_union_of_columns(tmp_path):
    path = tmp_path / "x.csv"
    D.write_csv(path, [{"a": 1}, {"a": 2, "b": 3}])
    assert path.read_text().splitlines() == ["a,b", "1,", "2,3"]


def test_repeat_conditions_cover_cap_and_hysteresis_with_each_seed():
    exp = experiment_config()
    r = D.repeat_conditions(exp)
    assert len(r) == len(exp["matrix"]["cap_multiple"]) * len(exp["matrix"]["hysteresis"]) * len(exp["repeat"]["seeds"])
    assert {c["attack"] for c in r} == {"darbeli"} and {c["floor"] for c in r} == {1}
    assert len({c["id"] for c in r}) == len(r)
    main_seeds = {c["seed"] for c in D.conditions(exp)}
    assert not main_seeds & {c["seed"] for c in r}          # ana deneyin seed'leriyle çakışmaz


def test_rerun_keeps_original_seed():
    exp = experiment_config()
    first = {c["id"]: c for c in D.conditions(exp)}
    r = D.rerun_conditions(exp, ["darbeli_taban1_sinir5_histacik"], copies=2)
    assert [c["id"] for c in r] == ["darbeli_taban1_sinir5_histacik_k1", "darbeli_taban1_sinir5_histacik_k2"]
    assert {c["seed"] for c in r} == {first["darbeli_taban1_sinir5_histacik"]["seed"]}
