"""Demo protokolü (v2). Ölçümlerde kullanılan v1 (src/protocol.py) DEĞİŞMEZ; v2 ayrı paket türleri kullanır.

v1'e göre farklar (docs/demo_downgrade_plan.md, results/SUMMARY.md bölüm 10):
  1. ACK kimlikli: 6 byte'lık v1 ACK'ine paylaşılan anahtarla 8 byte HMAC-SHA256 eklenir (14 byte).
     Anahtarı bilmeyen biri geçerli ACK üretemez.
  2. Tazelik: mesaj ID'si zaten imzalanan veridedir (protocol.signed_data). Ağ geçidi sensör başına son
     kabul ettiği ID'yi tutar; daha küçüğünü reddeder, aynısını (ACK'i kaybolmuş tekrar) yalnızca yeniden
     ACK'ler, uygulamaya ikinci kez vermez.
  3. Birleştirici birden çok tampon tutar: başka denemeye ait tek bir sahte parça, birikmiş parçaları
     sildiremez (yalnızca en eski tamponu itebilir; açığı kısmen kapatır).

Parça başlığı v1 ile aynı 13 byte'tır, yalnızca tür numarası farklıdır. Algoritma ve B her mesajda
değişebilir: ikisi de başlıkta ve imzalanan veridedir.
"""

import hashlib
import hmac
import struct
from collections import OrderedDict

from src.protocol import ALG_IDS, HEADER_BYTES, Header, fragment, signed_data  # noqa: F401

DATA2, ACK2 = 3, 4
TAG_BYTES = 8

_DATA = struct.Struct("!BBIBHHH")   # v1 ile aynı alanlar: tür, algoritma, mesaj ID, deneme, indeks, toplam, B
_ACK = struct.Struct("!BIB")        # tür, mesaj ID, deneme
ACK2_BYTES = _ACK.size + TAG_BYTES  # 14
ALG_NAMES = {v: k for k, v in ALG_IDS.items()}


def pack_data(header: Header, payload: bytes) -> bytes:
    return _DATA.pack(DATA2, header.alg_id, header.msg_id, header.attempt,
                      header.index, header.count, header.batch) + payload


def unpack_data(datagram: bytes) -> tuple[Header, bytes] | None:
    if len(datagram) <= HEADER_BYTES or datagram[0] != DATA2:
        return None
    return Header(*_DATA.unpack_from(datagram)[1:]), datagram[HEADER_BYTES:]


def _tag(key: bytes, body: bytes) -> bytes:
    """Kesilmiş HMAC-SHA256: ilk 8 byte."""
    return hmac.new(key, body, hashlib.sha256).digest()[:TAG_BYTES]


def pack_ack(key: bytes, msg_id: int, attempt: int) -> bytes:
    body = _ACK.pack(ACK2, msg_id, attempt)
    return body + _tag(key, body)


def unpack_ack(key: bytes, datagram: bytes) -> tuple[int, int] | str | None:
    """(mesaj ID, deneme); ACK biçiminde ama etiketi yanlışsa "sahte"; ACK değilse None."""
    if len(datagram) != ACK2_BYTES or datagram[0] != ACK2:
        return None
    body, tag = datagram[:_ACK.size], datagram[_ACK.size:]
    if not hmac.compare_digest(tag, _tag(key, body)):   # sabit süreli karşılaştırma
        return "sahte"
    return _ACK.unpack(body)[1:]


class Freshness:
    """Ağ geçidinde sensör başına son kabul edilen mesaj ID'si.

    check(): "yeni" (ilk kez, uygulamaya verilir), "tekrar" (son kabul edilenin aynısı: ACK'i
    kaybolmuş; yeniden ACK'lenir ama uygulamaya verilmez), "eski" (daha küçük ID: reddedilir).
    Yalnızca imzası doğrulanmış mesajdan sonra accept() çağrılmalı; yoksa saldırgan ID'yi ileri itebilir.
    """

    def __init__(self):
        self.last: int | None = None

    def check(self, msg_id: int) -> str:
        if self.last is None or msg_id > self.last:
            return "yeni"
        return "tekrar" if msg_id == self.last else "eski"

    def accept(self, msg_id: int) -> None:
        self.last = msg_id


class Reassembler:
    """Çok tamponlu birleştirici: her (algoritma, mesaj, deneme, toplam, B) için ayrı tampon.

    En çok `buffers` tampon tutulur; yeni bir bağlam gelince en eskisi atılır. v1'de tek tampon vardı
    ve başka bağlamdan tek bir parça birikmiş parçaları siliyordu.
    """

    def __init__(self, fragment_size: int, buffers: int = 2):
        self.fragment_size, self.buffers = fragment_size, buffers
        self._parts: OrderedDict[tuple, dict[int, bytes]] = OrderedDict()

    def add(self, h: Header, payload: bytes) -> bytes | None:
        is_last = h.index == h.count - 1
        if h.index >= h.count or len(payload) > self.fragment_size:
            return None
        if not is_last and len(payload) != self.fragment_size:
            return None
        context = (h.alg_id, h.msg_id, h.attempt, h.count, h.batch)
        if context not in self._parts:
            if len(self._parts) >= self.buffers:
                self._parts.popitem(last=False)       # en eski tampon
            self._parts[context] = {}
        parts = self._parts[context]
        parts[h.index] = payload
        if len(parts) < h.count:
            return None
        del self._parts[context]
        return b"".join(parts[i] for i in range(h.count))


def hmac_extra_uj(dev, security: dict) -> tuple[float, float]:
    """Teslim edilen mesaj başına v2'nin sensöre ek maliyeti (radyo, işlemci), µJ.

    Radyo: ACK'in fazladan etiket byte'ları alınır. İşlemci: HMAC-SHA256 doğrulaması
    (blok sayısı x blok başına cycle; configs/demo.yaml, security).
    """
    radio = security["hmac_tag_bytes"] * dev.rx_byte_uj
    cpu = security["hmac_blocks"] * security["sha256_block_cycles"] * dev.cycle_uj
    return radio, cpu
