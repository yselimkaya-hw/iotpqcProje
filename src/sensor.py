"""Gönderen: okumaları toplar, imzalar, parçalar ve ACK gelene kadar mesajın tamamını yollar."""

import argparse
import csv
import random
import socket
import time
from pathlib import Path

from src import protocol, signatures
from src.config import Config, load


def wait_for_ack(sock, msg_id: int, deadline_ns: int) -> tuple[int, int] | None:
    """Süre dolana kadar bu mesajın ACK'ini bekler: (geliş anı, ACK'teki deneme no) ya da None.

    Önceki bir denemenin geç kalan ACK'i de geçerlidir: alıcı mesajı doğrulamıştır.
    """
    while (remaining := deadline_ns - time.monotonic_ns()) > 0:
        sock.settimeout(remaining / 1e9)
        try:
            datagram, _ = sock.recvfrom(2048)
        except TimeoutError:
            return None
        now = time.monotonic_ns()
        ack = protocol.unpack_ack(datagram)
        if ack is not None and ack[0] == msg_id:
            return now, ack[1]
    return None


def send_message(cfg: Config, sock, dest, msg_id: int, message: bytes) -> dict:
    """Mesajı ACK gelene ya da max_attempts dolana kadar baştan sona gönderir."""
    parts = protocol.fragment(message, cfg.fragment_bytes)
    if len(parts) > 65535:
        raise ValueError("mesaj 65535 parçadan uzun")
    wait_ns = int(cfg.wait_ms(len(parts)) * 1e6)
    send_times, bytes_sent, ack = [], 0, None

    for attempt in range(1, cfg.max_attempts + 1):
        send_times.append(time.monotonic_ns())
        for index, payload in enumerate(parts):
            header = protocol.Header(protocol.ALG_IDS[cfg.algorithm], msg_id, attempt,
                                     index, len(parts), cfg.batch)
            bytes_sent += sock.sendto(protocol.pack_data(header, payload), dest)
        ack = wait_for_ack(sock, msg_id, send_times[-1] + wait_ns)
        if ack is not None:
            break

    return {"fragments": len(parts), "attempts": len(send_times), "send_times_ns": send_times,
            "bytes_sent": bytes_sent, "success": ack is not None,
            "ack_ns": ack[0] if ack else None, "ack_attempt": ack[1] if ack else None}


def run(cfg: Config, secret_key: bytes, sock, dest) -> tuple[list[dict], list[dict]]:
    """Bütün mesajları gönderir; (mesaj satırları, okuma satırları) döndürür."""
    rng = random.Random(cfg.seed)
    interval_ns = int(cfg.reading_interval_ms * 1e6)
    start = time.monotonic_ns()
    messages, readings_log = [], []

    for msg_id in range(cfg.messages):
        # k. okumanın üretim anı sabit takvime bağlıdır: start + k * aralık. Böylece
        # sensör, önceki mesaj hâlâ gönderilirken de okuma üretmeye devam etmiş olur.
        first = msg_id * cfg.batch
        created = [start + (first + i) * interval_ns for i in range(cfg.batch)]
        readings = rng.randbytes(cfg.batch * cfg.reading_bytes)

        # Son okuma üretilene kadar bekle (önceki mesaj geciktiyse bu an çoktan geçmiştir).
        time.sleep(max(0, created[-1] - time.monotonic_ns()) / 1e9)
        sign_start = time.monotonic_ns()
        signature = signatures.sign(
            cfg.algorithm,
            protocol.signed_data(cfg.algorithm, msg_id, cfg.batch, cfg.reading_bytes, readings),
            secret_key)
        sign_end = time.monotonic_ns()
        # İstenirse sensörün (Cortex-M4) imzalama süresine tamamla; kuyruk gerçekçi oluşsun.
        # sign_ms sütunu her zaman bu bilgisayarda ölçülen ham süredir.
        emulated_end = sign_start + int(cfg.sign_emulation_ms * 1e6)
        time.sleep(max(0, emulated_end - time.monotonic_ns()) / 1e9)

        result = send_message(cfg, sock, dest, msg_id, readings + signature)
        ack = result["ack_ns"]
        # Başarısız mesajda gecikme tanımsızdır: boş kalır, 0 yazılmaz.
        latencies = [(ack - t) / 1e6 if ack else None for t in created]
        messages.append({
            "msg_id": msg_id, "algorithm": cfg.algorithm, "batch": cfg.batch,
            "signature_bytes": len(signature), "first_reading_ns": created[0],
            "queue_wait_ms": (sign_start - created[-1]) / 1e6,
            "sign_ms": (sign_end - sign_start) / 1e6,
            **result,
            "send_times_ns": ";".join(map(str, result["send_times_ns"])),
            "latency_mean_ms": sum(latencies) / len(latencies) if ack else None,
        })
        readings_log += [{"msg_id": msg_id, "reading": first + i, "created_ns": t, "latency_ms": lat}
                         for i, (t, lat) in enumerate(zip(created, latencies))]
    return messages, readings_log


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--secret-key", type=Path, required=True)
    parser.add_argument("--gateway", default="10.0.0.2")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    cfg = load(args.config)

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", 0))
        messages, readings = run(cfg, args.secret_key.read_bytes(), sock, (args.gateway, cfg.port))
    write_csv(args.out_dir / "messages.csv", messages)
    write_csv(args.out_dir / "readings.csv", readings)


if __name__ == "__main__":
    main()
