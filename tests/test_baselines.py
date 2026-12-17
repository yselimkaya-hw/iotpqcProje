"""Sabit seçimler ve kural tabanlı seçici."""

from src import baselines, device, selector
from src.selector import Condition

SET = selector.load_settings()
DEV = device.load().without(SET.exclude)
SC = {s.name: s for s in SET.scenarios}
FIXED, RULE = baselines.load()


def choose(name, p, floor=1, ram=64):
    return baselines.rule_choice(RULE, DEV, SC[name], Condition(p, 50, 98), SET, floor, ram)


def test_rule_by_hand():
    assert choose("endustriyel", 1) == ("ML-DSA-44", 10)
    assert choose("endustriyel", 5) == ("Falcon-padded-512", 5)
    assert choose("endustriyel", 5, ram=16) == ("ML-DSA-44", 5)    # Falcon 16 KB'ye sığmaz
    assert choose("endustriyel", 5, floor=2)[0] == "ML-DSA-44"     # Falcon kategori 1
    assert choose("endustriyel", 5, floor=3)[0] == "ML-DSA-65"
    assert choose("yavas", 1) == ("ML-DSA-44", 5)                  # B=10 dolana kadar 90 s geçer


def test_pick_uses_small_implementation_when_ram_is_low():
    opts = selector.candidates(DEV, SC["endustriyel"], Condition(1, 50, 98), SET)
    assert baselines.pick(opts, ("ML-DSA-44", 10), 64).impl.name == "m4f"
    assert baselines.pick(opts, ("ML-DSA-44", 10), 16).impl.name == "m4fstack"
    assert "RAM" in baselines.pick(opts, ("Falcon-padded-512", 5), 16).violations(SET, 1, 16)


def test_selector_is_never_more_expensive():
    opts = selector.candidates(DEV, SC["endustriyel"], Condition(1, 50, 98), SET)
    best = selector.select(opts, SET, 1, 64)
    for choice in FIXED.values():
        c = baselines.pick(opts, choice, 64)
        assert c.violations(SET, 1, 64) or c.objective("enerji") >= best.objective("enerji")
