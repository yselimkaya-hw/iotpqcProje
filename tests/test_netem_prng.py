from pathlib import Path

import pytest

from src import experiment, grid, netem_prng

ROOT = Path(__file__).resolve().parent.parent


def test_replay_reproduces_a_measured_run():
    """Çekirdeğin üretecini doğru yazdıysak, ölçülen her mesajın deneme sayısı aynen çıkar."""
    g = grid.load(ROOT / "configs" / "runs_service_f98.yaml")
    name = "Falcon-512_B1_p10_D10_f98"   # parça sayısı mesajdan mesaja değişen koşu
    if not (g.raw_dir / name).is_dir():
        pytest.skip("ham ölçüm yok")
    cfg, messages = g.configs[name], experiment.read_csv(g.raw_dir / name / "messages.csv")
    attempts, delivered = netem_prng.replay([int(m["fragments"]) for m in messages],
                                            cfg.loss_pct, [cfg.seed], cfg.max_attempts)
    assert list(attempts[:, 0]) == [int(m["attempts"]) for m in messages]
    assert list(delivered[:, 0]) == [m["success"] == "True" for m in messages]


def test_loss_rate_and_lossless():
    losses = netem_prng.Netem(range(20_000), 10)
    assert sum(losses.lost().mean() for _ in range(20)) / 20 == pytest.approx(0.10, abs=0.003)
    attempts, delivered = netem_prng.replay([5, 5], 0, [1, 2], 10)
    assert (attempts == 1).all() and delivered.all()
