"""Demo protokolü v2: HMAC'li ACK, tazelik, çok tamponlu birleştirici."""

from src import protocol_v2 as v2
from src.protocol import Header

KEY = b"k" * 32


def test_ack_roundtrip_and_size():
    ack = v2.pack_ack(KEY, 7, 2)
    assert len(ack) == v2.ACK2_BYTES == 14
    assert v2.unpack_ack(KEY, ack) == (7, 2)


def test_forged_ack_is_detected():
    ack = bytearray(v2.pack_ack(KEY, 7, 2))
    ack[1] ^= 1                                    # mesaj ID'sini değiştir, etiket eski
    assert v2.unpack_ack(KEY, bytes(ack)) == "sahte"
    assert v2.unpack_ack(b"x" * 32, v2.pack_ack(KEY, 7, 2)) == "sahte"   # başka anahtar
    assert v2.unpack_ack(KEY, b"\x02" + bytes(5)) is None                 # v1 ACK'i v2 değildir


def test_data_roundtrip_and_v1_is_not_v2():
    h = Header(2, 9, 1, 0, 3, 10)
    assert v2.unpack_data(v2.pack_data(h, b"abc")) == (h, b"abc")
    from src import protocol
    assert v2.unpack_data(protocol.pack_data(h, b"abc")) is None


def test_freshness():
    f = v2.Freshness()
    assert f.check(5) == "yeni"
    f.accept(5)
    assert (f.check(5), f.check(4), f.check(6)) == ("tekrar", "eski", "yeni")


def parts(msg_id, attempt, message=b"0123456789", size=4):
    chunks = v2.fragment(message, size)
    return [(Header(2, msg_id, attempt, i, len(chunks), 1), c) for i, c in enumerate(chunks)]


def test_single_fake_fragment_does_not_reset_reassembly():
    r = v2.Reassembler(4, buffers=2)
    real = parts(1, 1)
    assert r.add(*real[0]) is None and r.add(*real[1]) is None
    fake = Header(2, 1, 9, 0, 3, 1)                # başka deneme numaralı sahte parça
    assert r.add(fake, b"XXXX") is None
    assert r.add(*real[2]) == b"0123456789"        # v1'de burada parçalar silinmiş olurdu


def test_oldest_buffer_is_evicted():
    r = v2.Reassembler(4, buffers=2)
    a, b, c = parts(1, 1), parts(2, 1), parts(3, 1)
    r.add(*a[0]), r.add(*b[0]), r.add(*c[0])       # a en eski: atılır
    assert r.add(*a[1]) is None and r.add(*a[2]) is None
    assert r.add(*c[1]) is None and r.add(*c[2]) == b"0123456789"
