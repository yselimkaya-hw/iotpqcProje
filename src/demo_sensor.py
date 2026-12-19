"""Demo sensörü: her mesajdan önce (algoritma, B) seçer, okumaları imzalar ve protokol v2 ile gönderir.

Her mesajda:
  1. Kayıp ve gecikme tahmini (yalnızca kendi ACK'lerinden) -> Adapter.decide -> (aday, deneme sınırı).
     Güvenlik tabanı, histerezis ve enerji sınırı Adapter'dadır (src/adaptive.py).
  2. B okuma sabit takvime göre üretilir (k. okuma t0 + k*T_s anında); son okuma beklenir.
  3. İmzalama: bilgisayarda liboqs ile, sonra süre Cortex-M4'ün imzalama süresine tamamlanır (kuyruk
     gerçekçi oluşsun). Her algoritmanın kendi anahtarı vardır.
  4. Mesaj ACK gelene ya da deneme sınırı dolana kadar baştan gönderilir. ACK'in HMAC'i yanlışsa
     sayılır ve yok sayılır (sahte ACK).
  5. Enerji: Device.energy_uj (radyo + imzalama) + v2'nin teslim edilen mesaj başına HMAC eki.
Her mesajın sonucu sensor.jsonl'e yazılır.

Zaman aşımı kurulumdaki D ile hesaplanır (configs/demo.yaml); tahmin yalnızca seçim için kullanılır.

Kullanım: python -m src.demo_sensor --run-dir D --t0 NS --floor 1 --cap 5 --hysteresis on
"""

import argparse
import random
import socket
import time
from pathlib import Path

from src import demo, protocol, protocol_v2, signatures
from src.adaptive import LossEstimator, RttEstimator
from src.model import analytic
from src.selector import Condition, model_inputs


def wait_for_ack(sock, hmac_key: bytes, msg_id: int, deadline_ns: int, counters: dict):
    """(geliş anı, ACK'teki deneme) ya da None. Sahte (etiketi yanlış) ACK'ler sayılıp atlanır."""
    while (remaining := deadline_ns - time.monotonic_ns()) > 0:
        sock.settimeout(remaining / 1e9)
        try:
            datagram, _ = sock.recvfrom(4096)
        except TimeoutError:
            return None
        now = time.monotonic_ns()
        ack = protocol_v2.unpack_ack(hmac_key, datagram)
        if ack == "sahte":
            counters["forged_acks"] += 1
        elif ack is not None and ack[0] == msg_id:
            return now, ack[1]
    return None


def run(cfg: dict, run_dir: Path, t0_ns: int, floor: int, cap: float | None, hysteresis: bool,
        duration_s: float, dest: tuple, seed: int, bind: str = "127.0.0.1") -> None:
    model = demo.Model(cfg)
    adapter = model.adapter(floor, cap, hysteresis)
    nominal_choice = model.nominal_choice(floor)
    nominal = nominal_choice.objective("enerji")
    secret = demo.read_keys(run_dir / "keys", "sk")
    hmac_key = (run_dir / "keys" / "hmac.key").read_bytes()
    extra_radio, extra_cpu = protocol_v2.hmac_extra_uj(model.dev, cfg["security"])
    est = cfg["estimator"]
    loss, rtt = LossEstimator(est["window_attempts"]), RttEstimator(est["rtt_gain"])
    reading_bytes = model.settings.link["reading_bytes"]
    interval_ns = int(model.scenario.interval_ms * 1e6)
    rng = random.Random(seed)                       # okuma içerikleri
    log = demo.JsonLog(run_dir / "sensor.jsonl")
    log.write(type="basla", floor=floor, cap_multiple=cap, hysteresis=hysteresis,
              nominal_uj=nominal, nominal={"algorithm": nominal_choice.impl.algorithm,
                                           "implementation": nominal_choice.impl.name,
                                           "batch": nominal_choice.batch,
                                           "category": nominal_choice.impl.nist_category},
              scenario=model.scenario.name, interval_ms=model.scenario.interval_ms,
              deadline_ms=model.scenario.deadline_ms, duration_s=duration_s)
    counters = {"forged_acks": 0}
    msg_id, next_reading = 0, 0

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((bind, 0))
        while True:
            estimate = loss.loss_pct()
            seen = (0.0 if estimate is None else estimate,
                    cfg["delay_ms"] if rtt.delay is None else rtt.delay)
            c = adapter.decide(*seen)
            impl, batch = c.impl, c.batch
            created = [t0_ns + (next_reading + i) * interval_ns for i in range(batch)]
            if (created[-1] - t0_ns) / 1e9 > duration_s:
                break
            time.sleep(max(0, created[-1] - time.monotonic_ns()) / 1e9)

            readings = rng.randbytes(batch * reading_bytes)
            sign_start = time.monotonic_ns()
            signature = signatures.sign(impl.algorithm, protocol.signed_data(
                impl.algorithm, msg_id, batch, reading_bytes, readings), secret[impl.algorithm])
            time.sleep(max(0, sign_start + int(impl.sign_ms * 1e6) - time.monotonic_ns()) / 1e9)

            net, _, _ = model_inputs(impl, batch, model.scenario,
                                     Condition(0, cfg["delay_ms"], cfg["fragment_bytes"]), model.settings)
            message = readings + signature
            parts = protocol.fragment(message, cfg["fragment_bytes"])
            n = len(parts)
            wait_ns = int(net.wait_ms(n) * 1e6)
            max_attempts = adapter.max_attempts or net.max_attempts
            send_times, ack = [], None
            for attempt in range(1, max_attempts + 1):
                send_times.append(time.monotonic_ns())
                for index, payload in enumerate(parts):
                    header = protocol.Header(protocol.ALG_IDS[impl.algorithm], msg_id, attempt, index,
                                             n, batch)
                    sock.sendto(protocol_v2.pack_data(header, payload), dest)
                ack = wait_for_ack(sock, hmac_key, msg_id, send_times[-1] + wait_ns, counters)
                if ack:
                    break
            attempts, delivered = len(send_times), ack is not None

            # Tahmincileri güncelle. RTT, ACK'in ait olduğu denemenin gönderiminden ölçülür.
            loss.add(n, attempts, delivered)
            if delivered:
                transmit = (analytic.attempt_ms(net, n, len(message), impl.gateway_verify_ms)
                            - 2 * net.delay_ms)
                rtt.add((ack[0] - send_times[ack[1] - 1]) / 1e6, transmit)
            radio, sign = model.dev.energy_uj(impl, len(message), n, attempts, delivered)
            energy = radio + sign + delivered * (extra_radio + extra_cpu)
            on_time = sum(delivered and (ack[0] - t) / 1e6 <= model.scenario.deadline_ms for t in created)
            log.write(type="mesaj", msg_id=msg_id, sign_t=round((sign_start - t0_ns) / 1e9, 3),
                      end_t=round(demo.now_s(t0_ns), 3), algorithm=impl.algorithm,
                      implementation=impl.name, batch=batch, category=impl.nist_category, n=n,
                      attempts=attempts, max_attempts=max_attempts, delivered=delivered, on_time=on_time,
                      energy_uj=round(energy, 2), energy_per_reading_uj=round(energy / batch, 2),
                      est_loss=round(seen[0], 3), est_delay=round(seen[1], 1), fallback=adapter.fallback,
                      pending=list(adapter.pending) if adapter.pending else None, agreed=adapter.agreed,
                      since_change=adapter.since_change, forged_acks=counters["forged_acks"])
            msg_id += 1
            next_reading += batch
    log.write(type="bitti", t=round(demo.now_s(t0_ns), 3), messages=msg_id)
    log.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=demo.CONFIG)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--t0", type=int, required=True)
    parser.add_argument("--floor", type=int, required=True)
    parser.add_argument("--cap", default="5", help="enerji sınırı katı ya da 'yok'")
    parser.add_argument("--hysteresis", choices=["on", "off"], default="on")
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--gateway", default="127.0.0.1", help="loopback: aktarıcının adresi")
    parser.add_argument("--port", type=int, required=True, help="aktarıcının ya da ağ geçidinin portu")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--bind", default="127.0.0.1", help="netns modunda 0.0.0.0")
    args = parser.parse_args()
    cfg = demo.load_config(args.config)
    run(cfg, args.run_dir, args.t0, args.floor, None if args.cap == "yok" else float(args.cap),
        args.hysteresis == "on", args.duration, (args.gateway, args.port),
        cfg["seed"] if args.seed is None else args.seed, args.bind)


if __name__ == "__main__":
    main()
