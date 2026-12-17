from dataclasses import replace

import pytest

from src import device, selector
from src.selector import Condition

DEV, SET = device.load(), selector.load_settings()
SCENARIO = {s.name: s for s in SET.scenarios}


def options(name, p, d=50, f=98):
    return selector.candidates(DEV, SCENARIO[name], Condition(p, d, f), SET)


def test_filters_are_respected():
    opts = options("endustriyel", 1)
    for floor in SET.floors:
        for ram in SET.ram_budgets_kb:
            c = selector.select(opts, SET, floor, ram)
            assert c.impl.nist_category >= floor and c.ram_bytes <= ram * 1024
            assert c.rho < 1 and c.on_time >= 0.99 and c.success_rate >= 0.99


def test_byte_objective_is_energy_without_cpu():
    """Radyo çok pahalıysa enerji hedefi, byte hedefiyle aynı seçimi yapmalı."""
    opts = options("endustriyel", 5)
    by_bytes = selector.select(opts, SET, 1, 128, "byte")
    assert selector.select(opts, SET, 1, 128, "enerji", ratio_scale=1e9) == by_bytes


def test_batch_wait_counts_toward_deadline():
    # Stres: B=20'de en eski okuma 1,9 s bekler; gönderimle birlikte 2 s'yi aşar.
    c = next(c for c in options("stres", 0) if c.batch == 20 and c.impl.name == "m4f")
    assert c.rho < 1 and c.violations(SET, 1, 128) == ("deadline",)


def test_no_option_is_explained():
    opts = options("endustriyel", 20)
    assert selector.select(opts, SET, 3, 128) is None
    alone, counts = selector.explain_empty(opts, SET, 3, 128)
    assert counts["başarı"] > 0 and set(alone) <= set(selector.CONSTRAINTS)


def test_reference_and_oversized_fragment_are_excluded():
    assert all(c.impl.algorithm != "Ed25519" for c in options("cevre", 0))
    with pytest.raises(ValueError):
        options("cevre", 0, f=100)


def test_ram_budget_changes_implementation():
    opts = options("endustriyel", 0)
    assert selector.select(opts, SET, 2, 16).impl.name == "m4fstack"
    assert selector.select(opts, replace(SET), 2, 128).impl.name == "m4f"


def test_safety_margin_only_tightens_success():
    opts = options("cevre", 10)
    strict = replace(SET, min_success=0.995)
    assert selector.select(opts, SET, 1, 64).impl.algorithm == "Falcon-512"
    assert selector.select(opts, strict, 1, 64) is None
    for c in opts:
        assert set(c.violations(SET, 1, 64)) <= set(c.violations(strict, 1, 64))


def test_compare_selections_lists_only_changes():
    from scripts.compare_selections import KEY, compare
    row = dict.fromkeys(KEY, "x") | {"algorithm": "Falcon-512", "implementation": "m4f",
                                     "batch": "2", "energy_uj": "100"}
    assert compare({1: row}, {1: dict(row)}) == []
    changed, = compare({tuple("xxxxxx"): row}, {tuple("xxxxxx"): row | {"batch": "5", "energy_uj": "50"}})
    assert changed["after"].endswith("B=5") and changed["energy_change_pct"] == -50
