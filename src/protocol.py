"""Mesaj formatı, parçalama ve birleştirme. Ağdan ve imza kütüphanesinden bağımsızdır.

Mesaj  = okuma_1 | ... | okuma_B | imza            (B*d + s byte)
Parça  = 13 byte başlık + mesajın en fazla f byte'ı (f başlığı içermez)
ACK    = 6 byte
"""

import struct
from dataclasses import dataclass

DATA, ACK = 1, 2

# "!" = ağ byte sırası, dolgu yok.  B: 1 byte, H: 2 byte, I: 4 byte
_DATA = struct.Struct("!BBIBHHH")   # tür, algoritma, mesaj ID, deneme, indeks, toplam, B
_ACK = struct.Struct("!BIB")        # tür, mesaj ID, deneme
HEADER_BYTES = _DATA.size           # 13
ACK_BYTES = _ACK.size               # 6

# Başlıktaki 1 byte'lık algoritma numaraları. Sonradan değiştirilmemeli.
ALG_IDS = {"Falcon-512": 1, "ML-DSA-44": 2, "ML-DSA-65": 3, "SLH-DSA-SHA2-128s": 4, "Ed25519": 5,
           "Falcon-padded-512": 6}


@dataclass(frozen=True)
class Header:
    alg_id: int
    msg_id: int
    attempt: int   # 1'den başlar
    index: int     # 0'dan başlar
    count: int
    batch: int


def signed_data(alg: str, msg_id: int, batch: int, reading_bytes: int, readings: bytes) -> bytes:
    """İmzalanan veri. Baştaki alanlar mesajda yer kaplamaz ama imzayla korunur.

    Böylece saldırgan başlıktaki algoritmayı, mesaj numarasını ya da B'yi değiştirirse
    doğrulama başarısız olur.
    """
    return struct.pack("!BIHH", ALG_IDS[alg], msg_id, batch, reading_bytes) + readings


def fragment(message: bytes, size: int) -> list[bytes]:
    """Mesajı f = size byte'lık parçalara böler; yalnızca son parça kısa olabilir."""
    return [message[i:i + size] for i in range(0, len(message), size)]


def pack_data(header: Header, payload: bytes) -> bytes:
    return _DATA.pack(DATA, header.alg_id, header.msg_id, header.attempt,
                      header.index, header.count, header.batch) + payload


def unpack_data(datagram: bytes) -> tuple[Header, bytes] | None:
    """DATA parçasını çözer; başka bir şeyse None."""
    if len(datagram) <= HEADER_BYTES or datagram[0] != DATA:
        return None
    return Header(*_DATA.unpack_from(datagram)[1:]), datagram[HEADER_BYTES:]


def pack_ack(msg_id: int, attempt: int) -> bytes:
    return _ACK.pack(ACK, msg_id, attempt)


def unpack_ack(datagram: bytes) -> tuple[int, int] | None:
    """(mesaj ID, deneme) döndürür; geçerli bir ACK değilse None."""
    if len(datagram) != ACK_BYTES or datagram[0] != ACK:
        return None
    return _ACK.unpack(datagram)[1:]


class Reassembler:
    """Tek tamponlu birleştirici.

    Aynı anda tek bir denemenin parçalarını tutar. Başka bir mesajın ya da denemenin
    parçası gelince eldeki eksik parçalar atılır. Yani denemeler birbirini TAMAMLAMAZ:
    bir denemenin başarılı olması için n parçanın hepsi o denemede ulaşmalıdır.
    """

    def __init__(self, fragment_size: int):
        self.fragment_size = fragment_size
        self._context = None                  # indeks dışındaki başlık alanları
        self._parts: dict[int, bytes] = {}    # indeks -> veri

    def add(self, h: Header, payload: bytes) -> bytes | None:
        """Parçayı ekler. Mesaj tamamlandıysa mesajı, değilse None döndürür."""
        is_last = h.index == h.count - 1
        if h.index >= h.count or len(payload) > self.fragment_size:
            return None
        if not is_last and len(payload) != self.fragment_size:
            return None   # ortadaki parçalar tam f byte olmalı

        context = (h.alg_id, h.msg_id, h.attempt, h.count, h.batch)
        if context != self._context:
            self._context, self._parts = context, {}
        self._parts[h.index] = payload        # aynı parça iki kez gelirse sonuç değişmez

        if len(self._parts) < h.count:
            return None
        message = b"".join(self._parts[i] for i in range(h.count))
        self._context, self._parts = None, {}
        return message
