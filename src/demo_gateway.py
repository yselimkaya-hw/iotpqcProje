"""Demo ağ geçidi (protokol v2): birleştirir, güvenlik tabanını, tazeliği ve imzayı kontrol eder,
geçerli mesaja HMAC'li ACK gönderir. Her olay gateway.jsonl'e yazılır.

Kontrol sırası (ucuzdan pahalıya):
  1. algoritma tanınıyor mu ve kategorisi >= taban mı   (red: "taban")
     Asıl önemli savunma budur: ağ geçidi kategori 1 imzayı kabul ettiği sürece sistemin güvenliği
     kategori 1'dir; sensörün ne seçtiği önemli değildir.
  2. mesaj ID'si son kabul edilenden küçük mü          (red: "eski"; tekrar gönderim saldırısı)
  3. imza geçerli mi                                    (red: "imza")
  Geçerse ACK gönderilir; ID yeniyse mesaj uygulamaya verilir ("kabul"), aynıysa ACK'i kaybolmuş
  bir tekrardır ("tekrar"), yalnızca ACK yenilenir.

Kullanım: python -m src.demo_gateway --run-dir D --t0 NS --floor 1 [--port-offset N]
"""

import argparse
import signal
import socket
import threading
from pathlib import Path

from src import demo, protocol, protocol_v2, signatures


def check_signature(alg: str, public_key: bytes, h: protocol.Header, message: bytes,
                    reading_bytes: int) -> bool:
    split = h.batch * reading_bytes
    if len(message) <= split:
        return False
    readings, signature = message[:split], message[split:]
    data = protocol.signed_data(alg, h.msg_id, h.batch, reading_bytes, readings)
    return signatures.verify(alg, data, signature, public_key)


class Gateway:
    def __init__(self, cfg: dict, model: demo.Model, keys: dict[str, bytes], hmac_key: bytes,
                 floor: int, log: demo.JsonLog, t0_ns: int, buffers: int | None = None):
        self.keys, self.hmac_key, self.floor, self.log, self.t0_ns = keys, hmac_key, floor, log, t0_ns
        self.reading_bytes = model.settings.link["reading_bytes"]
        self.category = {i.algorithm: i.nist_category for i in model.dev.implementations}
        # buffers = 1: v1'in tek tamponlu davranışı (sahte parça saldırısını göstermek için)
        self.reassembler = protocol_v2.Reassembler(cfg["fragment_bytes"], buffers or cfg["reassembly_buffers"])
        self.freshness = protocol_v2.Freshness()

    def reject(self, h: protocol.Header, reason: str, alg: str | None) -> None:
        self.log.write(type="red", t=round(demo.now_s(self.t0_ns), 3), reason=reason,
                       msg_id=h.msg_id, attempt=h.attempt, algorithm=alg)

    def handle(self, datagram: bytes) -> bytes | None:
        """Bir datagramı işler; gönderilecek ACK'i (ya da None) döndürür."""
        parsed = protocol_v2.unpack_data(datagram)
        if parsed is None:
            return None
        h, payload = parsed
        message = self.reassembler.add(h, payload)
        if message is None:
            return None
        alg = protocol_v2.ALG_NAMES.get(h.alg_id)
        if alg not in self.keys or self.category.get(alg, 0) < self.floor:
            self.reject(h, "taban", alg)
            return None
        freshness = self.freshness.check(h.msg_id)
        if freshness == "eski":
            self.reject(h, "eski", alg)
            return None
        if not check_signature(alg, self.keys[alg], h, message, self.reading_bytes):
            self.reject(h, "imza", alg)
            return None
        if freshness == "yeni":
            self.freshness.accept(h.msg_id)
        self.log.write(type="kabul" if freshness == "yeni" else "tekrar", t=round(demo.now_s(self.t0_ns), 3),
                       msg_id=h.msg_id, attempt=h.attempt, algorithm=alg, batch=h.batch,
                       category=self.category[alg])
        return protocol_v2.pack_ack(self.hmac_key, h.msg_id, h.attempt)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=demo.CONFIG)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--t0", type=int, required=True)
    parser.add_argument("--floor", type=int, required=True)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port-offset", type=int, default=0)
    parser.add_argument("--buffers", type=int, help="birleştirici tampon sayısı (1: v1 davranışı)")
    args = parser.parse_args()
    cfg = demo.load_config(args.config)
    model = demo.Model(cfg)
    log = demo.JsonLog(args.run_dir / "gateway.jsonl")
    gateway = Gateway(cfg, model, demo.read_keys(args.run_dir / "keys", "pk"),
                      (args.run_dir / "keys" / "hmac.key").read_bytes(), args.floor, log, args.t0,
                      args.buffers)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        sock.bind((args.bind, cfg["ports"]["gateway"] + args.port_offset))
        sock.settimeout(0.1)
        print("READY", flush=True)
        while not stop.is_set():
            try:
                datagram, sender = sock.recvfrom(4096)
            except TimeoutError:
                continue
            ack = gateway.handle(datagram)
            if ack is not None:
                sock.sendto(ack, sender)
    log.close()


if __name__ == "__main__":
    main()
