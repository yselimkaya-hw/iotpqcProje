"""HMAC'li ACK maliyet hesabı."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import hmac_ack_cost as H  # noqa: E402
from src import device  # noqa: E402


def test_extra_energy_by_hand():
    dev = device.load()
    radio, cpu = H.extra_per_message_uj(dev, 1)
    # 8 byte * 32 µs * 18,8 mA * 3,3 V ; 4 blok * 5000 cycle * 40 mA * 3,3 V / 168 MHz
    assert radio == pytest.approx(8 * 0.032 * 18.8 * 3.3)
    assert cpu == pytest.approx(4 * 5000 * 40 * 3.3 * 1000 / 168e6)


def test_cycle_scale_only_changes_cpu():
    dev = device.load()
    r1, c1 = H.extra_per_message_uj(dev, 1)
    r10, c10 = H.extra_per_message_uj(dev, 10)
    assert r1 == r10 and c10 == pytest.approx(10 * c1)
