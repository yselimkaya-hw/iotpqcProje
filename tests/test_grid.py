from pathlib import Path

import pytest

from scripts.run_grid import TMP_PREFIX, pending_configs
from src import config, grid

GRID = Path(__file__).resolve().parent.parent / "configs" / "grid.yaml"


def test_grid_size_and_derived_values():
    g = grid.load(GRID)
    assert len(g.configs) == 5 * 5 * 7 * 4 * 2 == 1400
    cfg = g.configs["ML-DSA-44_B5_p10_D200_f50"]
    assert (cfg.batch, cfg.loss_pct, cfg.delay_ms, cfg.fragment_bytes) == (5, 10, 200, 50)
    assert cfg.timeout_ms == 2 * 200 + 50 and cfg.messages >= 30
    # Her yapılandırmanın seed'i farklı ve her yüklemede aynı
    assert len({c.seed for c in g.configs.values()}) > 1390
    assert grid.load(GRID).configs == g.configs


def test_config_dump_round_trip(tmp_path):
    for cfg in list(grid.load(GRID).configs.values())[::97]:
        (tmp_path / "c.toml").write_text(config.dump(cfg))
        assert config.load(tmp_path / "c.toml") == cfg


def finish(raw, name, cfg):
    (raw / name).mkdir()
    (raw / name / "config.toml").write_text(config.dump(cfg))


def test_resume_skips_only_completed(tmp_path):
    g = grid.load(GRID)
    everything = pending_configs(g, tmp_path)
    assert sorted(everything) == sorted(g.configs) and everything != list(g.configs)
    done, partial = everything[0], everything[1]
    finish(tmp_path, done, g.configs[done])
    (tmp_path / (TMP_PREFIX + partial)).mkdir()      # yarım kalan ölçüm
    remaining = pending_configs(g, tmp_path)
    assert done not in remaining and partial in remaining and len(remaining) == 1399


def test_resume_refuses_different_parameters(tmp_path):
    from dataclasses import replace
    g = grid.load(GRID)
    name, cfg = next(iter(g.configs.items()))
    finish(tmp_path, name, replace(cfg, messages=99))
    with pytest.raises(ValueError, match="farklı parametre"):
        pending_configs(g, tmp_path)


def test_estimate_grows_with_loss_and_is_at_least_generation_time():
    c = grid.load(GRID).configs
    assert grid.estimate_seconds(c["ML-DSA-44_B5_p10_D50_f100"]) > \
        grid.estimate_seconds(c["ML-DSA-44_B5_p0_D50_f100"])
    assert grid.estimate_seconds(c["Ed25519_B20_p0_D10_f100"]) >= 30 * 20 * 0.1
