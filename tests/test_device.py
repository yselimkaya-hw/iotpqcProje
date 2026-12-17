import pytest

from src import device

DEV = device.load()


def test_energy_constants():
    assert DEV.tx_byte_uj == pytest.approx(17.4e-3 * 3.3 * 32e-6 * 1e6)      # I * V * 32 us
    assert DEV.cycle_uj == pytest.approx(40e-3 * 3.3 / 168e6 * 1e6)
    assert DEV.default("Falcon-512").sign_ms == pytest.approx(133.75, abs=0.01)


def test_frame_limit():
    assert DEV.frame_bytes(98) == 127
    DEV.check_fragment(98)
    with pytest.raises(ValueError, match="En büyük f = 98"):
        DEV.check_fragment(100)


def test_radio_bytes():
    # 3 parça: mesaj + 3 * (6 PHY + 11 MAC + 13 başlık) + 6LoWPAN 4 + 5 + 5
    assert DEV.attempt_radio_bytes(250, 3) == 250 + 90 + 14
    assert DEV.attempt_radio_bytes(96, 1) == 96 + 30          # tek parçada 6LoWPAN başlığı yok
    assert DEV.ack_radio_bytes == 23


def test_energy_and_ram():
    impl = DEV.default("ML-DSA-44")
    radio, sign = DEV.energy_uj(impl, 2452, 26, attempts=2, success=1)
    assert sign == pytest.approx(impl.sign_cycles * DEV.cycle_uj)            # bir kez imzalanır
    assert radio == pytest.approx(2 * DEV.attempt_radio_bytes(2452, 26) * DEV.tx_byte_uj
                                  + 23 * DEV.rx_byte_uj)
    assert DEV.ram_bytes(impl, 10, 32, 98) == 44816 + 320 + 2420 + 13 + 98
