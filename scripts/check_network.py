#!/usr/bin/env python3
"""netem ayarlarının gerçekten uygulandığını ping ile doğrular.

Kullanım (önce sudo scripts/net_up.sh):
    sudo python3 scripts/check_network.py [--config configs/network_check.toml]

Her senaryo için üç şey kontrol edilir:
  1. Ortalama RTT beklenen değere yakın mı?
  2. Ping kaybı 1-(1-p)^2 ile uyumlu mu?
  3. tc sayaçlarına göre her yönün kaybı ayrı ayrı p ile uyumlu mu?
"""

import argparse
import csv
import json
import math
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATEWAY_IP = "10.0.0.2"                                       # net_common.sh ile aynı
DIRECTIONS = {"sensor": "veth-s", "gateway": "veth-g"}        # namespace -> çıkış arayüzü
HEADER_BYTES = 14 + 20 + 8                                    # Ethernet + IP + ICMP


def expected_rtt_ms(delay_ms: float, rate_kbit: float, payload_bytes: int) -> float:
    """Gidiş + dönüş: her yönde gecikme ve paketi hatta basma süresi."""
    # bit / (kbit/s) = ms
    transmit_ms = (payload_bytes + HEADER_BYTES) * 8 / rate_kbit if rate_kbit else 0.0
    return 2 * (delay_ms + transmit_ms)


def expected_ping_loss(p: float) -> float:
    """Ping'in başarılı olması için hem istek hem cevap ulaşmalı: (1-p)^2."""
    return 1 - (1 - p) ** 2


def loss_matches(lost: int, total: int, p: float, z: float) -> bool:
    """Gözlenen kayıp, p olasılıklı binom dağılımıyla z standart sapma içinde uyumlu mu?

    p = 0 veya 1 iken sapma 0 olur, yani birebir eşitlik aranır.
    """
    if total == 0:
        return False
    sigma = math.sqrt(p * (1 - p) / total)
    return abs(lost / total - p) <= z * sigma + 1e-12


def parse_ping(output: str) -> tuple[int, int, float | None]:
    """ping özetinden (gönderilen, alınan, ortalama RTT ms) okur. Hiç cevap yoksa RTT None."""
    counts = re.search(r"(\d+) packets transmitted, (\d+) received", output)
    if not counts:
        raise ValueError(f"ping çıktısı anlaşılamadı:\n{output}")
    rtt = re.search(r"min/avg/max/mdev = [\d.]+/([\d.]+)/", output)
    return int(counts[1]), int(counts[2]), float(rtt[1]) if rtt else None


def run(*cmd: str, ok_codes: tuple[int, ...] = (0,)) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    if result.returncode not in ok_codes:
        sys.exit(f"HATA: {' '.join(cmd)}\n{result.stderr or result.stdout}")
    return result.stdout


def netem_counters(namespace: str) -> tuple[int, int]:
    """(düşürülen, toplam) paket. tc'nin 'packets' sayacı düşürülenleri içermez."""
    out = run("ip", "netns", "exec", namespace,
              "tc", "-s", "-j", "qdisc", "show", "dev", DIRECTIONS[namespace], "root")
    stats = json.loads(out)[0]
    return stats["drops"], stats["drops"] + stats["packets"]


def run_scenario(sc: dict, cfg: dict) -> dict:
    """Bir senaryoyu uygular, ölçer ve CSV satırı olarak döndürür."""
    rate = f"{sc['rate_kbit']}kbit" if sc["rate_kbit"] else "none"
    run(str(ROOT / "scripts" / "net_set.sh"), "--delay", f"{sc['delay_ms']}ms",
        "--loss", str(sc["loss_pct"]), "--rate", rate, "--seed", str(cfg["seed"]))

    # ping, cevapsız paket olunca 1 döndürür; kayıplı ağda bu bir hata değildir.
    sent, received, rtt = parse_ping(run(
        "ip", "netns", "exec", "sensor", "ping", "-q", "-n",
        "-c", str(sc["count"]), "-i", str(cfg["interval_ms"] / 1000),
        "-s", str(cfg["payload_bytes"]), "-W", "2", GATEWAY_IP, ok_codes=(0, 1)))
    s_lost, s_total = netem_counters("sensor")
    g_lost, g_total = netem_counters("gateway")

    p, z = sc["loss_pct"] / 100, cfg["z"]
    want_rtt = expected_rtt_ms(sc["delay_ms"], sc["rate_kbit"], cfg["payload_bytes"])
    want_loss = expected_ping_loss(p)
    rtt_ok = rtt is not None and abs(rtt - want_rtt) <= cfg["rtt_tolerance_ms"]
    ping_ok = loss_matches(sent - received, sent, want_loss, z)
    directions_ok = loss_matches(s_lost, s_total, p, z) and loss_matches(g_lost, g_total, p, z)
    return {
        "scenario": sc["name"], "seed": cfg["seed"],
        "delay_ms": sc["delay_ms"], "loss_pct": sc["loss_pct"], "rate_kbit": sc["rate_kbit"],
        "sent": sent, "received": received,
        "rtt_expected_ms": round(want_rtt, 3), "rtt_measured_ms": rtt,
        "ping_loss_expected_pct": round(100 * want_loss, 3),
        "ping_loss_measured_pct": round(100 * (sent - received) / sent, 3),
        "sensor_to_gateway_loss_pct": round(100 * s_lost / max(s_total, 1), 3),
        "gateway_to_sensor_loss_pct": round(100 * g_lost / max(g_total, 1), 3),
        "rtt_ok": rtt_ok, "ping_loss_ok": ping_ok, "direction_loss_ok": directions_ok,
    }


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    # sudo ile çalışınca dosya root'a ait olur; asıl kullanıcıya geri ver.
    if "SUDO_UID" in os.environ:
        os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))


def main() -> int:
    parser = argparse.ArgumentParser(description="netem ayarlarını ping ile doğrular")
    parser.add_argument("--config", type=Path, default=ROOT / "configs" / "network_check.toml")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "network_check.csv")
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("HATA: root yetkisi gerekli: sudo python3 scripts/check_network.py")

    cfg = tomllib.loads(args.config.read_text())
    rows = []
    try:
        for sc in cfg["scenario"]:
            print(f"\n[{sc['name']}] tek yön: {sc['delay_ms']} ms, %{sc['loss_pct']} kayıp, "
                  f"{sc['rate_kbit'] or 'sınırsız'} kbit/s, {sc['count']} ping", flush=True)
            r = run_scenario(sc, cfg)
            rows.append(r)
            mark = {True: "GEÇTİ", False: "KALDI"}
            print(f"  RTT        beklenen {r['rtt_expected_ms']:>7} ms  "
                  f"ölçülen {r['rtt_measured_ms']} ms  {mark[r['rtt_ok']]}")
            print(f"  ping kaybı beklenen %{r['ping_loss_expected_pct']:<6}    "
                  f"ölçülen %{r['ping_loss_measured_pct']}  {mark[r['ping_loss_ok']]}")
            print(f"  yön kaybı  beklenen %{r['loss_pct']:<6}    "
                  f"sensor->gateway %{r['sensor_to_gateway_loss_pct']}, "
                  f"gateway->sensor %{r['gateway_to_sensor_loss_pct']}  "
                  f"{mark[r['direction_loss_ok']]}", flush=True)
    finally:
        # Yarıda kesilse bile bir sonraki deneye ayar kalmasın.
        subprocess.run([str(ROOT / "scripts" / "net_set.sh"), "--clear"], capture_output=True)

    write_csv(rows, args.out)
    ok = all(r["rtt_ok"] and r["ping_loss_ok"] and r["direction_loss_ok"] for r in rows)
    print(f"\nSonuç: {'TÜM KONTROLLER GEÇTİ' if ok else 'BAŞARISIZ KONTROL VAR'}  ({args.out})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
