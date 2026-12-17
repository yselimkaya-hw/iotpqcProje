from pathlib import Path

import pytest

from scripts.analyze_boundary import verdict
from src import grid
from src.model import queueing

CONFIGS = Path(__file__).resolve().parent.parent / "configs"


def test_long_runs_select_rho_range_with_sensor_signing_time():
    g = grid.load(CONFIGS / "runs_long.yaml")
    assert g.configs and g.raw_dir.name == "raw_long"
    for cfg in g.configs.values():
        rho = queueing.service(cfg, grid.costs(cfg)).mean / (cfg.batch * cfg.reading_interval_ms)
        assert 0.7 <= rho < 1 and cfg.messages >= 200 and cfg.sign_emulation_ms > 0


def test_boundary_runs_are_near_the_threshold():
    g = grid.load(CONFIGS / "runs_boundary.yaml")
    for cfg in g.configs.values():
        assert 0.95 <= queueing.service(cfg, grid.costs(cfg)).success_rate < 0.999
        assert cfg.reading_interval_ms == 0 and cfg.messages >= 500


def test_frame_check_rejects_f100(tmp_path):
    text = (CONFIGS / "runs_service_f98.yaml").read_text().replace("[98]", "[100]")
    (tmp_path / "g.yaml").write_text(text)
    with pytest.raises(ValueError, match="En büyük f = 98"):
        grid.load(tmp_path / "g.yaml")


def test_verdict():
    assert verdict(0.995, 0.991, 0.998, 0.99) == "doğrulandı"
    assert verdict(0.995, 0.970, 0.985, 0.99) == "UYUŞMUYOR"
    assert verdict(0.985, 0.980, 0.992, 0.99) == "belirsiz"
