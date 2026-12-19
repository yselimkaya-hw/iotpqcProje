"""Loopback modunda bağlantı ve saldırgan: sensör ile ağ geçidi arasındaki UDP aktarıcısı (sudo gerekmez).

netem'in yaptığını yapar ve saldırganı da içerir:
  - kayıp: her paket, iki yönde de bağımsız olarak p olasılığıyla atılır (netem "loss random"),
  - hız: her yönde paketler sırayla hatta basılır, (uzunluk + 42 byte Ethernet/IP/UDP) * 8 / hız
    (analitik model ve netem "rate" ile aynı hesap),
  - gecikme: hatta basıldıktan sonra sabit D ms.
Kayıp hızdan önce uygulanır: atılan paket hatta yer kaplamaz (netem'de de öyle).

Saldırılar (configs/demo.yaml, demo.attacks):
  surekli  kayıp oranını yükseltir;  darbeli  aynısını period_s açık / period_s kapalı;
  hedefli  her denemede kill_attempt olasılıkla o denemenin TEK bir parçasını düşürür. Tek parça
           yeter, çünkü kayıp parçada bütün mesaj yeniden gönderilir.

Saldırı zaman çizelgesine göre açılır; ayrıca kontrol portuna gelen "saldiri <ad>" komutuyla
(ekrandaki tuşlar) hemen değiştirilebilir. Durum relay.jsonl'e yazılır.

Kullanım (scripts/demo.py başlatır):
  python -m src.relay --run-dir D --t0 NS --attack surekli [--port-offset N] [--config C]
"""

import argparse
import heapq
import random
import select
import socket
import time
from pathlib import Path

from src import demo, protocol_v2
from src.config import LOWER_HEADER_BYTES

RATE_KBIT = 250


class Link:
    """Bir yönün hız ve gecikme kuyruğu: paketin karşıya varacağı anı hesaplar."""

    def __init__(self, delay_ms: float, rate_kbit: float = RATE_KBIT):
        self.delay_ns, self.rate_kbit, self.busy_until = int(delay_ms * 1e6), rate_kbit, 0

    def arrival_ns(self, now_ns: int, size: int) -> int:
        start = max(now_ns, self.busy_until)
        self.busy_until = start + int((size + LOWER_HEADER_BYTES) * 8 / self.rate_kbit * 1e6)
        return self.busy_until + self.delay_ns


class Attacker:
    """Hangi paketin atılacağına karar verir. Rastgelelik seed'lidir (tekrarlanabilir kayıp dizisi)."""

    def __init__(self, cfg: dict, tl: demo.Timeline, seed: int):
        self.cfg, self.tl, self.rng = cfg, tl, random.Random(seed)
        self.manual: str | None = None              # ekrandan verilen komut zaman çizelgesini ezer
        self.manual_since = 0.0
        self.targets: dict[tuple[int, int], int] = {}   # (mesaj, deneme) -> düşürülecek parça
        self.dropped = {"kayip": 0, "hedefli": 0}
        self.passed = 0

    def attack(self, t: float) -> tuple[str, float]:
        """(o anki saldırı, saldırının başlangıcından beri geçen süre)"""
        if self.manual is not None:
            return self.manual, t - self.manual_since
        return self.tl.scheduled_attack(t), t - self.tl.normal_s

    def state(self, t: float) -> tuple[str, float, float]:
        name, since = self.attack(t)
        loss, kill = demo.link_state(self.cfg, name, since)
        return name, loss, kill

    def drop(self, t: float, datagram: bytes, upstream: bool) -> bool:
        _, loss, kill = self.state(t)
        if self.rng.random() < loss:
            self.dropped["kayip"] += 1
            return True
        parsed = protocol_v2.unpack_data(datagram) if upstream and kill else None
        if parsed:
            h = parsed[0]
            target = (h.msg_id, h.attempt)
            if target not in self.targets:      # denemenin ilk görülen parçasında karar ver
                self.targets[target] = self.rng.randrange(h.count) if self.rng.random() < kill else -1
                if len(self.targets) > 1000:
                    self.targets.pop(next(iter(self.targets)))
            if self.targets[target] == h.index:
                self.dropped["hedefli"] += 1
                return True
        self.passed += 1
        return False


def run(cfg: dict, run_dir: Path, t0_ns: int, tl: demo.Timeline, port_offset: int, seed: int,
        stop_after_s: float) -> None:
    ports = {k: v + port_offset for k, v in cfg["ports"].items()}
    log = demo.JsonLog(run_dir / "relay.jsonl")
    attacker = Attacker(cfg, tl, seed)
    up, down = Link(cfg["delay_ms"]), Link(cfg["delay_ms"])
    from_sensor = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    from_sensor.bind(("127.0.0.1", ports["relay"]))
    to_gateway = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    to_gateway.bind(("127.0.0.1", 0))
    control = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    control.bind(("127.0.0.1", ports["control"]))
    for s in (from_sensor, to_gateway):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    gateway = ("127.0.0.1", ports["gateway"])
    sensor = None                                   # ilk paketten öğrenilir
    pending: list[tuple[int, int, socket.socket, bytes, tuple]] = []   # (varış, sıra, soket, veri, hedef)
    sequence, last_report, last_attack = 0, -1, None
    print("READY", flush=True)

    while (t := demo.now_s(t0_ns)) < stop_after_s:
        timeout = max(0.0, (pending[0][0] - time.monotonic_ns()) / 1e9) if pending else 0.2
        ready, _, _ = select.select([from_sensor, to_gateway, control], [], [], min(timeout, 0.2))
        now = time.monotonic_ns()
        t = demo.now_s(t0_ns)
        for s in ready:
            datagram, sender = s.recvfrom(4096)
            if s is control:
                words = datagram.decode().split()
                if len(words) == 2 and words[0] == "saldiri" and (words[1] == "yok"
                                                                  or words[1] in cfg["attacks"]):
                    attacker.manual, attacker.manual_since = words[1], t
                continue
            upstream = s is from_sensor
            if upstream:
                sensor = sender
            if attacker.drop(t, datagram, upstream):
                continue
            link, out, dest = (up, to_gateway, gateway) if upstream else (down, from_sensor, sensor)
            if dest is not None:
                heapq.heappush(pending, (link.arrival_ns(now, len(datagram)), sequence, out, datagram, dest))
                sequence += 1
        while pending and pending[0][0] <= time.monotonic_ns():
            _, _, out, datagram, dest = heapq.heappop(pending)
            out.sendto(datagram, dest)
        name, loss, kill = attacker.state(t)
        if int(t) != last_report or name != last_attack:   # saniyede bir ve saldırı değişince
            log.write(t=round(t, 3), attack=name, loss_pct=round(100 * loss, 2), kill_attempt=kill,
                      passed=attacker.passed, **attacker.dropped)
            last_report, last_attack = int(t), name
    log.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=demo.CONFIG)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--t0", type=int, required=True)
    parser.add_argument("--attack", default="surekli")
    parser.add_argument("--port-offset", type=int, default=0)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--duration", type=float)
    args = parser.parse_args()
    cfg = demo.load_config(args.config)
    tl = demo.timeline(cfg, args.attack)
    run(cfg, args.run_dir, args.t0, tl, args.port_offset,
        cfg["seed"] if args.seed is None else args.seed,
        (args.duration or tl.total_s) + 30)   # sensörün son mesajı bitsin diye pay


if __name__ == "__main__":
    main()
