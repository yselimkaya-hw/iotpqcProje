"""Gönderen ve alıcıyı 127.0.0.1 üzerinde uçtan uca dener. sudo ve netem gerekmez."""

import socket
import threading
from dataclasses import replace

import pytest

from src import gateway, protocol, sensor, signatures
from src.config import Config

CFG = Config(seed=1, algorithm="Falcon-512", batch=8, reading_bytes=32, messages=3,
             reading_interval_ms=1, fragment_bytes=100, timeout_ms=150, max_attempts=3, port=0,
             delay_ms=0, loss_pct=0, rate_kbit=0)


class FilterSocket:
    """Gerçek soketi sarar; edit(datagram) None döndürürse paketi 'kaybeder'."""

    def __init__(self, sock, edit):
        self._sock, self._edit = sock, edit
        self.settimeout, self.recvfrom = sock.settimeout, sock.recvfrom

    def sendto(self, datagram, dest):
        edited = self._edit(datagram)
        if edited is not None:
            self._sock.sendto(edited, dest)
        return len(datagram)


def transfer(cfg, edit_data=lambda d: d, edit_ack=lambda d: d):
    """(mesaj satırları, okuma satırları, alıcı satırları) döndürür."""
    public_key, secret_key = signatures.keygen(cfg.algorithm)
    received, stop = [], threading.Event()
    with socket.socket(type=socket.SOCK_DGRAM) as g, socket.socket(type=socket.SOCK_DGRAM) as s:
        g.bind(("127.0.0.1", 0))
        s.bind(("127.0.0.1", 0))
        thread = threading.Thread(target=gateway.run, args=(
            cfg, public_key, FilterSocket(g, edit_ack), stop, received.append))
        thread.start()
        try:
            messages, readings = sensor.run(
                cfg, secret_key, FilterSocket(s, edit_data), g.getsockname())
        finally:
            stop.set()
            thread.join()
    return messages, readings, received


@pytest.mark.parametrize("alg", signatures.ALGORITHMS)
def test_lossless_delivery(alg):
    cfg = replace(CFG, algorithm=alg, messages=2)
    messages, readings, received = transfer(cfg)
    assert [m["attempts"] for m in messages] == [1, 1] and all(m["success"] for m in messages)
    assert [r["valid"] for r in received] == [True, True]
    for m in messages:   # başlık + mesajın tamamı
        assert m["bytes_sent"] == m["fragments"] * 13 + 8 * 32 + m["signature_bytes"]
    assert len(readings) == 16


def test_latency_includes_batch_wait():
    cfg = replace(CFG, messages=1, reading_interval_ms=20)
    _, readings, _ = transfer(cfg)
    lat = [r["latency_ms"] for r in readings]
    assert lat[0] - lat[-1] == pytest.approx(7 * 20)   # ilk okuma 7 aralık daha fazla bekler


def test_lost_fragment_resends_whole_message():
    def drop(datagram):
        h, _ = protocol.unpack_data(datagram)
        return None if (h.msg_id, h.attempt, h.index) == (1, 1, 4) else datagram
    messages, _, received = transfer(CFG, edit_data=drop)
    assert [m["attempts"] for m in messages] == [1, 2, 1]
    assert messages[1]["bytes_sent"] == 2 * (messages[1]["fragments"] * 13 + 256
                                             + messages[1]["signature_bytes"])
    assert [(r["msg_id"], r["attempt"]) for r in received] == [(0, 1), (1, 2), (2, 1)]


def test_lost_ack_makes_gateway_ack_again():
    messages, _, received = transfer(
        replace(CFG, messages=1),
        edit_ack=lambda d: None if protocol.unpack_ack(d)[1] == 1 else d)
    assert messages[0]["success"] and messages[0]["attempts"] == 2
    assert len(received) == 2


def test_gives_up_after_max_attempts():
    messages, readings, received = transfer(replace(CFG, messages=1), edit_data=lambda d: None)
    assert not messages[0]["success"] and messages[0]["attempts"] == CFG.max_attempts
    assert messages[0]["latency_mean_ms"] is None and readings[0]["latency_ms"] is None
    assert received == []


def test_tampered_reading_is_rejected_without_ack():
    def flip(datagram):   # 0. parçanın son byte'ı bir okumaya aittir
        h, _ = protocol.unpack_data(datagram)
        return datagram[:-1] + bytes([datagram[-1] ^ 1]) if h.index == 0 else datagram
    messages, _, received = transfer(replace(CFG, messages=1), edit_data=flip)
    assert not messages[0]["success"]
    assert [r["valid"] for r in received] == [False] * CFG.max_attempts


def test_config_rejects_bad_values_and_scales_wait():
    with pytest.raises(ValueError):
        replace(CFG, algorithm="RSA")
    with pytest.raises(ValueError):
        replace(CFG, delay_ms=100)     # timeout 150 ms <= 2 * 100 ms
    assert CFG.wait_ms(10) == 150      # hız sınırsız
    assert replace(CFG, rate_kbit=250).wait_ms(10) == pytest.approx(150 + 10 * 155 * 8 / 250)


def test_signing_emulation_delays_sending_but_keeps_raw_time():
    messages, _, _ = transfer(replace(CFG, messages=1, sign_emulation_ms=80))
    m = messages[0]
    sign_start = m["first_reading_ns"] + 7 * 1_000_000 + m["queue_wait_ms"] * 1e6
    first_send = int(m["send_times_ns"].split(";")[0])
    assert (first_send - sign_start) / 1e6 == pytest.approx(80, abs=10) and m["sign_ms"] < 40


def test_back_to_back_sending():
    messages, _, _ = transfer(replace(CFG, reading_interval_ms=0))
    assert all(m["success"] for m in messages)
