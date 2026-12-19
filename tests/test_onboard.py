"""Sensör sürümündeki analitik seçici (firmware/selector/model.c) Python seçicisiyle aynı olmalı."""

import csv
import random
import shutil
from pathlib import Path

import pytest

from src import device, onboard, selector
from src.selector import Condition

SET = selector.load_settings()
DEV = device.load().without(SET.exclude)
SCENARIOS = {s.name: s for s in SET.scenarios}
ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(shutil.which("cc") is None, reason="C derleyicisi yok")


@pytest.fixture(scope="module")
def host(tmp_path_factory):
    return onboard.Host(onboard.build_host(onboard.to_header(DEV, SET), tmp_path_factory.mktemp("c")))


def call(host, scenario, loss, delay, fragment, floor, ram, runs=4, messages=2500):
    s = SCENARIOS[scenario]
    return host.select(loss, delay, fragment, s.interval_ms, s.deadline_ms, ram, floor, runs, messages)


def test_header_is_up_to_date():
    """Depodaki model_data.h ayarlardan üretilenle aynı olmalı (scripts/onboard_model.py)."""
    assert (ROOT / "firmware/selector/model_data.h").read_text() == onboard.to_header(DEV, SET)


def test_same_choice_as_selection_csv(host):
    with (ROOT / "results/selection.csv").open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["objective"] == "enerji"]
    cands = onboard.candidates(DEV, SET)
    for r in random.Random(3).sample(rows, 300):
        index, _, _ = call(host, r["scenario"], float(r["loss_pct"]), float(r["delay_ms"]),
                           int(r["fragment_bytes"]), int(r["nist_floor"]), int(r["ram_kb"]))
        got = (cands[index][0].algorithm, cands[index][0].name, cands[index][1]) if index >= 0 \
            else ("", "", 0)
        assert got == (r["algorithm"], r["implementation"], int(r["batch"] or 0))


def test_energy_matches_python_in_float_precision(host):
    scenario = SCENARIOS["endustriyel"]
    best = selector.select(selector.candidates(DEV, scenario, Condition(3, 50, 98), SET), SET, 1, 64)
    index, count, energy = call(host, "endustriyel", 3, 50, 98, 1, 64)
    assert energy == pytest.approx(best.objective("enerji"), rel=1e-5)
    assert count.evaluated == len(onboard.candidates(DEV, SET))


def test_no_option_needs_no_monte_carlo(host):
    """%20 kayıpta hiçbir aday başarı kısıtını geçemez: deadline hiç hesaplanmaz."""
    index, count, _ = call(host, "endustriyel", 20, 50, 98, 1, 64)
    assert index == -1 and count.mc_runs == 0 and count.samples == 0
