"""Sabit uzunluklu Falcon kampanyası: koşul listesi ve analiz (uydurma ölçümle)."""

from pathlib import Path

import pytest

from scripts import analyze_falcon_padded as afp
from src import grid, netem_prng, selector
from src.model import analytic

CONFIG = Path(__file__).resolve().parent.parent / "configs" / "runs_falcon_padded.yaml"


def test_points_are_read_one_by_one():
    g = grid.load(CONFIG)
    assert len(g.configs) == 8
    assert all(c.algorithm == "Falcon-padded-512" and c.messages == 500 for c in g.configs.values())


def test_points_are_selected_by_the_selector():
    """Her koşul, en az bir senaryoda taban 1 ve 64 KB'de aynı B ile seçiliyor olmalı."""
    settings = selector.load_settings()
    dev = afp.grid.device.load().without(settings.exclude)
    for c in grid.load(CONFIG).configs.values():
        cond = selector.Condition(c.loss_pct, c.delay_ms, c.fragment_bytes)
        best = [selector.select(selector.candidates(dev, sc, cond, settings), settings, 1, 64)
                for sc in settings.scenarios]
        assert (c.algorithm, c.batch) in [(b.impl.algorithm, b.batch) for b in best if b]


def test_compare_accepts_what_netem_would_give():
    """netem hesabındaki denemelerden kurulan ölçüm, modelle ve netem ile uyumlu çıkmalı."""
    cfg = grid.load(CONFIG).configs["Falcon-padded-512_B10_p5_D200_f98"]
    e = afp.expectation(cfg)
    costs = grid.costs(cfg)
    group, = analytic.size_groups(cfg, costs)
    attempts, delivered = netem_prng.replay([e["n"]] * cfg.messages, cfg.loss_pct, [cfg.seed],
                                            cfg.max_attempts)
    last = analytic.attempt_ms(cfg, group.n, group.message_bytes, costs.verify_ms)
    messages = []
    for a, ok in zip(attempts[:, 0], delivered[:, 0]):
        sends = [(costs.sign_ms + i * cfg.wait_ms(e["n"])) * 1e6 for i in range(a)]
        messages.append({"fragments": str(e["n"]), "attempts": str(a), "success": str(bool(ok)),
                         "receiver_valid": "True", "first_reading_ns": "0", "queue_wait_ms": "0",
                         "send_times_ns": ";".join(str(round(s)) for s in sends),
                         "ack_ns": str(round(sends[-1] + last * 1e6)) if ok else ""})
    r = afp.compare(cfg, messages, e)
    assert r["same_as_netem"] and abs(r["attempts_z"]) < 4
    assert r["service_measured_ms"] == pytest.approx(e["service_ms"], rel=0.15)
