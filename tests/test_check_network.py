import pytest

from scripts.check_network import expected_ping_loss, expected_rtt_ms, loss_matches, parse_ping

PING = """--- 10.0.0.2 ping statistics ---
200 packets transmitted, 181 received, 9.5% packet loss, time 1990ms
rtt min/avg/max/mdev = 40.100/40.250/41.000/0.100 ms
"""


def test_expected_rtt():
    assert expected_rtt_ms(20, 0, 64) == 40
    # (58 + 42) byte = 800 bit; 250 kbit/s'de 3.2 ms, iki yönde 6.4 ms
    assert expected_rtt_ms(20, 250, 58) == pytest.approx(46.4)


def test_expected_ping_loss_counts_both_directions():
    assert expected_ping_loss(0.05) == pytest.approx(0.0975)


def test_loss_matches():
    assert loss_matches(195, 2000, 0.0975, 3)
    assert not loss_matches(100, 2000, 0.0975, 3)   # kayıp tek yöne uygulansaydı yakalanmalı
    assert loss_matches(0, 300, 0, 3)
    assert not loss_matches(1, 300, 0, 3)           # kayıp yokken tek kayıp bile hatadır
    assert not loss_matches(0, 0, 0, 3)             # hiç paket yoksa doğrulanmış sayılmaz


def test_parse_ping():
    assert parse_ping(PING) == (200, 181, 40.25)
    assert parse_ping("5 packets transmitted, 0 received, 100% packet loss") == (5, 0, None)
    with pytest.raises(ValueError):
        parse_ping("ping: connect: Network is unreachable")
