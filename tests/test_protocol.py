import random

import pytest

from src import model
from src.protocol import (ALG_IDS, HEADER_BYTES, Header, Reassembler, fragment, pack_ack, pack_data,
                          signed_data, unpack_ack, unpack_data)

F = 100


def make(message, attempt=1, msg_id=7):
    """Mesajı (başlık, veri) parçalarına çevirir."""
    parts = fragment(message, F)
    return [(Header(1, msg_id, attempt, i, len(parts), 8), p) for i, p in enumerate(parts)]


def feed(reassembler, pieces):
    return [reassembler.add(h, p) for h, p in pieces]


# --- parçalama ---

@pytest.mark.parametrize("length", [1, 99, 100, 101, 200, 911, 8112])
def test_fragment_sizes_match_model(length):
    message = random.Random(length).randbytes(length)
    parts = fragment(message, F)
    assert len(parts) == model.fragments(1, 0, length, F)      # n = ceil(uzunluk / f)
    assert all(len(p) == F for p in parts[:-1]) and 1 <= len(parts[-1]) <= F
    assert b"".join(parts) == message


def test_header_round_trip():
    header = Header(alg_id=4, msg_id=2**32 - 1, attempt=255, index=65534, count=65535, batch=300)
    datagram = pack_data(header, b"veri")
    assert HEADER_BYTES == 13 and len(datagram) == 13 + 4
    assert unpack_data(datagram) == (header, b"veri")


def test_data_and_ack_are_not_confused():
    ack = pack_ack(5, 2)
    assert len(ack) == 6 and unpack_ack(ack) == (5, 2)
    assert unpack_data(ack) is None
    assert unpack_ack(pack_data(Header(1, 5, 2, 0, 1, 1), b"x")) is None
    assert unpack_data(b"") is None and unpack_ack(b"") is None


# --- birleştirme ---

@pytest.mark.parametrize("length", [1, 100, 101, 911])
def test_reassembly_in_any_order(length):
    message = random.Random(1).randbytes(length)
    pieces = make(message)
    random.Random(2).shuffle(pieces)
    results = feed(Reassembler(F), pieces)
    assert results[-1] == message and results[:-1] == [None] * (len(pieces) - 1)


@pytest.mark.parametrize("missing", range(10))
def test_any_missing_fragment_prevents_completion(missing):
    pieces = make(bytes(911))
    del pieces[missing]
    assert feed(Reassembler(F), pieces) == [None] * 9


def test_duplicate_does_not_count_as_new_fragment():
    pieces = make(bytes(250))
    r = Reassembler(F)
    assert feed(r, [pieces[0], pieces[0], pieces[1]]) == [None] * 3
    assert r.add(*pieces[2]) == bytes(250)


def test_attempts_do_not_complete_each_other():
    """1. denemede yalnızca 0. parça, 2. denemede yalnızca 1. parça eksikse mesaj tamamlanmaz."""
    message = random.Random(3).randbytes(250)
    r = Reassembler(F)
    assert feed(r, make(message, attempt=1)[1:]) == [None] * 2
    second = make(message, attempt=2)
    assert feed(r, [second[0], second[2]]) == [None] * 2
    assert feed(r, make(message, attempt=3))[-1] == message


def test_new_message_replaces_incomplete_one():
    r = Reassembler(F)
    feed(r, make(b"a" * 250, msg_id=1)[:2])
    assert feed(r, make(b"b" * 250, msg_id=2))[-1] == b"b" * 250


def test_malformed_fragments_are_ignored():
    r = Reassembler(F)
    assert r.add(Header(1, 7, 1, 3, 3, 8), b"x") is None            # indeks >= toplam
    assert r.add(Header(1, 7, 1, 0, 0, 8), b"x") is None            # toplam 0
    assert r.add(Header(1, 7, 1, 0, 2, 8), b"kisa") is None         # ortadaki parça kısa
    assert r.add(Header(1, 7, 1, 0, 1, 8), bytes(F + 1)) is None    # f'den uzun
    message = bytes(250)
    assert feed(r, make(message))[-1] == message                    # sonrası etkilenmez


def test_signed_data_covers_context():
    base = signed_data("Falcon-512", 1, 8, 32, b"okuma")
    assert base != signed_data("ML-DSA-44", 1, 8, 32, b"okuma")
    assert base != signed_data("Falcon-512", 2, 8, 32, b"okuma")
    assert base != signed_data("Falcon-512", 1, 9, 32, b"okuma")


def test_every_algorithm_has_an_id():
    from src.signatures import ALGORITHMS
    assert set(ALG_IDS) == set(ALGORITHMS) and len(set(ALG_IDS.values())) == len(ALG_IDS)


# --- model ---

def test_model():
    assert model.fragments(8, 32, 655, 100) == 10
    q = model.attempt_success(10, 0.1)
    assert q == pytest.approx(0.9 ** 11)
    assert model.expected_attempts(q, 10**6) == pytest.approx(1 / q)
    assert model.expected_attempts(1.0, 10) == 1
    assert model.expected_attempts(0.0, 10) == 10
