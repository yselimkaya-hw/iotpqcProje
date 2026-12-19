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

Protokol saldırıları (v2'nin her birini nasıl karşıladığı yanında):
  sahte_ack    her denemenin ilk parçası görülünce sensöre sahte etiketli ACK yollar ve denemelerin
               kill_attempt kadarında mesajı düşürür. v1'de sensör bu mesajı teslim edildi sanardı
               (sessiz kayıp); v2'de etiket tutmaz, sensör sayar ve yok sayar.
  tekrar       ağ geçidine ulaşmış bir mesajın parçalarını kaydeder, replay_period_s'de bir yeniden
               yollar. v1 kabul ederdi; v2'de ağ geçidi "eski" diye reddeder.
  sahte_parca  her denemenin ortasına aynı mesaja ait, başka deneme numaralı tek bir sahte parça sokar.
               Tek tamponlu birleştiricide (v1; --buffers 1) birikmiş parçalar silinir, deneme boşa
               gider; v2'nin iki tamponu buna dayanır.
Sahte ACK sensöre hemen, eski mesaj ağ geçidine hemen yollanır. Sahte parça gerçek parçaların arasına
girmelidir (öncesinde varsa ilk gerçek parça onun tamponunu siler); bu yüzden aynı kuyruğa konur.

Saldırı zaman çizelgesine göre açılır; ayrıca koşu klasöründeki "kontrol" dosyasına yazılan
"saldiri <ad>" komutuyla (ekrandaki tuşlar) hemen değiştirilebilir. Durum relay.jsonl'e yazılır.

netns modunda (--mode netns) kayıp, gecikme ve hızı netem uygular; aktarıcı gateway namespace'inde
çalışır, yalnızca saldırgandır ve kayıp saldırılarında netem'in kayıp oranını değiştirir.

Kullanım (scripts/demo.py başlatır):
  python -m src.relay --run-dir D --t0 NS --attack surekli [--port-offset N] [--config C]
"""

import argparse
import heapq
import random
import select
import socket
import subprocess
import time
from pathlib import Path

from src import demo, protocol_v2
from src.config import LOWER_HEADER_BYTES

RATE_KBIT = 250


class Link:
    """Bir yönün hız ve gecikme kuyruğu: paketin karşıya varacağı anı hesaplar."""

    def __init__(self, delay_ms: float, rate_kbit: float | None = RATE_KBIT):
        """rate_kbit = None: hız sınırı yok (netns modunda hızı netem uygular)."""
        self.delay_ns, self.rate_kbit, self.busy_until = int(delay_ms * 1e6), rate_kbit, 0

    def arrival_ns(self, now_ns: int, size: int) -> int:
        if self.rate_kbit is None:
            return now_ns + self.delay_ns
        start = max(now_ns, self.busy_until)
        self.busy_until = start + int((size + LOWER_HEADER_BYTES) * 8 / self.rate_kbit * 1e6)
        return self.busy_until + self.delay_ns


class Attacker:
    """Hangi paketin atılacağına karar verir. Rastgelelik seed'lidir (tekrarlanabilir kayıp dizisi)."""

    def __init__(self, cfg: dict, tl: demo.Timeline, seed: int, emulate_loss: bool = True):
        """emulate_loss = False (netns modu): rastgele kaybı netem uygular, burada yalnızca hedefli düşürme."""
        self.cfg, self.tl, self.rng, self.emulate_loss = cfg, tl, random.Random(seed), emulate_loss
        self.manual: str | None = None              # ekrandan verilen komut zaman çizelgesini ezer
        self.manual_since = 0.0
        self.targets: dict[tuple[int, int], int] = {}   # (mesaj, deneme) -> düşürülecek parça
        self.dropped = {"kayip": 0, "hedefli": 0}
        self.passed = 0
        self.injected = {"sahte_ack": 0, "tekrar": 0, "sahte_parca": 0, "v1_sessiz_kayip": 0}
        self.recorded: dict[tuple[int, int], list[bytes]] = {}   # tekrar için: (mesaj, deneme) -> parçalar
        self.complete: list[list[bytes]] = []                   # bütün parçaları görülmüş denemeler
        self.seen_attempts: dict[tuple[int, int], None] = {}     # sıralı küme: en eskisi önce atılır
        self.last_replay = 0.0

    def options(self, t: float) -> dict:
        """O anki saldırının ayarları (protokol saldırıları için)."""
        name, _ = self.attack(t)
        return {} if name == "yok" else self.cfg["attacks"][name]

    def inject(self, t: float, datagram: bytes) -> list[tuple[str, bytes]]:
        """Sensörden gelen bir parça görüldükten sonra enjekte edilecek paketler: [(hedef, veri)].

        hedef: "sensor" (hemen) ya da "gateway_arkasina" (aynı kuyrukta, bu parçanın arkasından).
        Parçanın kendisi (atılmadıysa) ayrıca iletilir.
        """
        parsed = protocol_v2.unpack_data(datagram)
        if parsed is None:
            return []
        h = parsed[0]
        opts, out = self.options(t), []
        attempt = (h.msg_id, h.attempt)
        first = attempt not in self.seen_attempts
        if first:
            self.seen_attempts[attempt] = None
            if len(self.seen_attempts) > 1000:
                self.seen_attempts.pop(next(iter(self.seen_attempts)))
        # Tekrar saldırısı için kayıt (yalnızca mesajın ilk denemesi, tam görülürse)
        parts = self.recorded.setdefault(attempt, [])
        parts.append(datagram)
        if len(parts) == h.count:
            self.complete.append(self.recorded.pop(attempt))
            self.complete = self.complete[-20:]
        if len(self.recorded) > 50:
            self.recorded.pop(next(iter(self.recorded)))
        if opts.get("forge_ack") and first:
            body = bytes([protocol_v2.ACK2]) + h.msg_id.to_bytes(4, "big") + bytes([h.attempt])
            out.append(("sensor", body + self.rng.randbytes(protocol_v2.TAG_BYTES)))   # anahtar yok: rastgele etiket
            self.injected["sahte_ack"] += 1
        if opts.get("inject_fragment") and h.index == h.count // 2:
            # Deneme numarası 255: sensörün hiç kullanmadığı bir deneme (K <= 10)
            fake = protocol_v2.Header(h.alg_id, h.msg_id, 255, h.index, h.count, h.batch)
            # Gerçek parçaların ARASINA girmeli: aynı kuyruğa, ortadaki parçanın arkasına konur
            out.append(("gateway_arkasina", protocol_v2.pack_data(fake, self.rng.randbytes(len(parsed[1])))))
            self.injected["sahte_parca"] += 1
        return out

    def replay(self, t: float) -> list[bytes]:
        """Tekrar saldırısı: zamanı geldiyse kaydedilmiş en eski tam denemenin parçaları."""
        period = self.options(t).get("replay_period_s")
        if not period or t - self.last_replay < period or len(self.complete) < 2:
            return []
        self.last_replay = t
        self.injected["tekrar"] += 1
        return self.complete[0]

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
        if self.emulate_loss and self.rng.random() < loss:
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
                if self.options(t).get("forge_ack") and h.attempt == 1:
                    # v1'de sensör ilk denemedeki sahte ACK'i kabul eder ve bu mesajı bir daha
                    # göndermezdi: sessiz kayıp. v2'de sayılır ama bir şey değiştirmez.
                    self.injected["v1_sessiz_kayip"] += 1
                return True
        self.passed += 1
        return False


class NetemControl:
    """netns modunda kayıp oranını değiştirir (iki yönde). Gecikme ve hız sabit kalır.

    `tc qdisc change` kullanılır: kuyruktaki paketler silinmez (net_set.sh qdisc'i silip yeniden kurar,
    bu da saldırı açılıp kapanırken fazladan kayıp yaratırdı). Root gerektirir; ilk kurulum
    scripts/demo.py'de net_set.sh ile yapılır. Namespace ve arayüz adları scripts/net_common.sh'tekilerdir.
    """

    def __init__(self, cfg: dict, seed: int, suffix: str = ""):
        self.cfg, self.seed, self.changes = cfg, seed, 0
        self.ends = [(f"sensor{suffix}", "veth-s"), (f"gateway{suffix}", "veth-g")]
        self.loss = cfg["base_loss_pct"] / 100

    def set(self, loss: float) -> None:
        if abs(loss - self.loss) < 1e-9:
            return
        self.changes += 1
        for i, (namespace, interface) in enumerate(self.ends):
            # Her değişiklikte ve her yönde farklı ama tekrarlanabilir tohum
            seed = (self.seed * 1000 + self.changes * 2 + i) % (2 ** 31)
            subprocess.run(["ip", "netns", "exec", namespace, "tc", "qdisc", "change", "dev", interface,
                            "root", "netem", "limit", "10000", "delay", f"{self.cfg['delay_ms']}ms",
                            "loss", "random", f"{100 * loss:g}%", "seed", str(seed),
                            "rate", f"{RATE_KBIT}kbit"], check=True, capture_output=True)
        self.loss = loss


def read_command(path: Path, last: float) -> tuple[str | None, float]:
    """Ekranın yazdığı komut dosyası ("saldiri <ad>"); değiştiyse (komut, yeni zaman damgası).

    Ekran ve aktarıcı netns modunda farklı ağ namespace'lerindedir; dosya ikisinden de görünür.
    """
    try:
        mtime = path.stat().st_mtime_ns
    except FileNotFoundError:
        return None, last
    if mtime == last:
        return None, last
    return path.read_text().strip(), mtime


def run(cfg: dict, run_dir: Path, t0_ns: int, tl: demo.Timeline, port_offset: int, seed: int,
        stop_after_s: float, mode: str = "loopback", bind: str = "127.0.0.1", net_suffix: str = "") -> None:
    """mode = "loopback": kayıp, gecikme ve hızı aktarıcı uygular.
    mode = "netns": bunları veth üzerindeki netem uygular; aktarıcı yalnızca saldırgandır (hedefli düşürme,
    enjeksiyon) ve kayıp saldırılarında netem'in kayıp oranını değiştirir."""
    ports = {k: v + port_offset for k, v in cfg["ports"].items()}
    log = demo.JsonLog(run_dir / "relay.jsonl")
    netns = mode == "netns"
    attacker = Attacker(cfg, tl, seed, emulate_loss=not netns)
    netem = NetemControl(cfg, seed, net_suffix) if netns else None
    delay = 0 if netns else cfg["delay_ms"]
    up, down = Link(delay, None if netns else RATE_KBIT), Link(delay, None if netns else RATE_KBIT)
    from_sensor = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    from_sensor.bind((bind, ports["relay"]))
    to_gateway = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    to_gateway.bind(("127.0.0.1", 0))
    for s in (from_sensor, to_gateway):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    gateway = ("127.0.0.1", ports["gateway"])
    command_file, command_stamp = run_dir / "kontrol", 0
    sensor = None                                   # ilk paketten öğrenilir
    pending: list[tuple[int, int, socket.socket, bytes, tuple]] = []   # (varış, sıra, soket, veri, hedef)
    sequence, last_report, last_attack, last_poll, lag_max_ms = 0, -1, None, 0.0, 0.0
    print("READY", flush=True)

    while (t := demo.now_s(t0_ns)) < stop_after_s:
        timeout = max(0.0, (pending[0][0] - time.monotonic_ns()) / 1e9) if pending else 0.2
        ready, _, _ = select.select([from_sensor, to_gateway], [], [], min(timeout, 0.2))
        now = time.monotonic_ns()
        t = demo.now_s(t0_ns)
        if t - last_poll >= 0.2:                    # komut dosyası ve netem kayıp oranı, saniyede 5 kez
            last_poll = t
            command, command_stamp = read_command(command_file, command_stamp)
            words = (command or "").split()
            if len(words) == 2 and words[0] == "saldiri" and (words[1] == "yok" or words[1] in cfg["attacks"]):
                attacker.manual, attacker.manual_since = words[1], t
            if netem:
                netem.set(attacker.state(t)[1])
        for s in ready:
            datagram, sender = s.recvfrom(4096)
            upstream = s is from_sensor
            if upstream:
                sensor = sender
            injected = attacker.inject(t, datagram) if upstream else []
            for target, packet in injected:
                if target == "sensor":
                    from_sensor.sendto(packet, sensor)
            if not attacker.drop(t, datagram, upstream):
                link, out, dest = (up, to_gateway, gateway) if upstream else (down, from_sensor, sensor)
                if dest is not None:
                    heapq.heappush(pending, (link.arrival_ns(now, len(datagram)), sequence, out, datagram, dest))
                    sequence += 1
            for target, packet in injected:
                if target == "gateway_arkasina":
                    heapq.heappush(pending, (up.arrival_ns(now, len(packet)), sequence, to_gateway, packet, gateway))
                    sequence += 1
        for packet in attacker.replay(t):
            to_gateway.sendto(packet, gateway)
        while pending and pending[0][0] <= (sent := time.monotonic_ns()):
            due, _, out, datagram, dest = heapq.heappop(pending)
            out.sendto(datagram, dest)
            # Zamanlama doğruluğu: paket planlanan andan ne kadar geç yollandı (paralel koşu kontrolü)
            lag_max_ms = max(lag_max_ms, (sent - due) / 1e6)
        name, loss, kill = attacker.state(t)
        if int(t) != last_report or name != last_attack:   # saniyede bir ve saldırı değişince
            log.write(t=round(t, 3), attack=name, loss_pct=round(100 * loss, 2), kill_attempt=kill,
                      passed=attacker.passed, **attacker.dropped, injected=dict(attacker.injected),
                      netem_changes=netem.changes if netem else None, lag_max_ms=round(lag_max_ms, 3))
            last_report, last_attack = int(t), name
    log.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=demo.CONFIG)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--t0", type=int, required=True)
    parser.add_argument("--attack", default="surekli")
    parser.add_argument("--port-offset", type=int, default=0)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--duration", type=float)
    parser.add_argument("--mode", choices=["loopback", "netns"], default="loopback")
    parser.add_argument("--bind", default="127.0.0.1", help="sensör tarafı (netns: 0.0.0.0)")
    parser.add_argument("--net-suffix", default="", help="namespace adı eki (NET_SUFFIX)")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    cfg = demo.load_config(args.config)
    tl = demo.timeline(cfg, args.attack)
    run(cfg, args.run_dir, args.t0, tl, args.port_offset,
        cfg["seed"] if args.seed is None else args.seed,
        (args.duration or tl.total_s) + 30,   # sensörün son mesajı bitsin diye pay
        args.mode, args.bind, args.net_suffix)


if __name__ == "__main__":
    main()
