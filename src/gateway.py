"""Alıcı: parçaları birleştirir, imzayı doğrular, imza geçerliyse ACK gönderir."""

import argparse
import csv
import signal
import socket
import threading
import time
from pathlib import Path

from src import protocol, signatures
from src.config import Config, load

FIELDS = ["msg_id", "attempt", "completed_ns", "verify_ms", "valid"]


def check_message(cfg: Config, public_key: bytes, h: protocol.Header, message: bytes) -> bool:
    """Mesajı okumalar ve imza olarak ayırır, imzayı doğrular."""
    split = h.batch * cfg.reading_bytes
    if len(message) <= split:
        return False   # imzaya yer kalmamış
    readings, signature = message[:split], message[split:]
    data = protocol.signed_data(cfg.algorithm, h.msg_id, h.batch, cfg.reading_bytes, readings)
    return signatures.verify(cfg.algorithm, data, signature, public_key)


def run(cfg: Config, public_key: bytes, sock, stop: threading.Event, on_message) -> None:
    """stop ayarlanana kadar dinler. Her tamamlanan mesaj için on_message(satır) çağırır."""
    reassembler = protocol.Reassembler(cfg.fragment_bytes)
    sock.settimeout(0.1)   # stop'u düzenli kontrol edebilmek için
    while not stop.is_set():
        try:
            datagram, sender = sock.recvfrom(2048)
        except TimeoutError:
            continue
        parsed = protocol.unpack_data(datagram)
        # Elimizdeki anahtar tek bir algoritmaya ait; başkasını iddia eden parçayı atla.
        if parsed is None or parsed[0].alg_id != protocol.ALG_IDS[cfg.algorithm]:
            continue
        header, payload = parsed
        message = reassembler.add(header, payload)
        if message is None:
            continue

        completed = time.monotonic_ns()
        valid = check_message(cfg, public_key, header, message)
        verify_ms = (time.monotonic_ns() - completed) / 1e6
        # Geçersiz imzada ACK yok: gönderen zaman aşımına uğrar. Daha önce alınmış bir
        # mesaj tekrar gelirse ACK'i kaybolmuş demektir; yeniden ACK gönderilir.
        if valid:
            sock.sendto(protocol.pack_ack(header.msg_id, header.attempt), sender)
        on_message({"msg_id": header.msg_id, "attempt": header.attempt, "completed_ns": completed,
                    "verify_ms": verify_ms, "valid": valid})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--public-key", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cfg = load(args.config)

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, args.out.open("w", newline="") as f:
        # Hız sınırı yokken parçalar toplu gelir; doğrulama sırasında taşma olmasın.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        sock.bind(("0.0.0.0", cfg.port))
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        print("READY", flush=True)   # run_experiment.py göndereni bundan sonra başlatır
        run(cfg, args.public_key.read_bytes(), sock, stop, writer.writerow)


if __name__ == "__main__":
    main()
