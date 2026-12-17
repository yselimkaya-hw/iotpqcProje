import pytest

from src.stats import mae, mape, r2, wilson


def test_error_metrics():
    assert r2([1, 2, 3], [1, 2, 3]) == 1
    assert r2([1, 2, 3], [2, 2, 2]) == 0
    assert mape([100, 200], [110, 180]) == pytest.approx(10)
    assert mape([0, 100], [5, 110]) == pytest.approx(10)      # sıfır ölçüm atlanır
    assert mae([0, 100], [5, 110]) == 7.5


def test_wilson():
    low, high = wilson(0, 30)
    assert low == 0 and high == pytest.approx(0.1135, abs=1e-3)
    low, high = wilson(15, 30)
    assert low < 0.5 < high and low == pytest.approx(1 - high)
