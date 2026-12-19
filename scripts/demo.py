#!/usr/bin/env python3
"""Canlı demo: uyarlamalı sensör, ağ geçidi ve saldırgan; canlı ekranla. İki mod: loopback (sudo gerekmez)
ve netns (namespace + netem; sudo gerekir).

Kullanım:
  .venv/bin/python scripts/demo.py                       # taban 1, 5x sınır, histerezis, sürekli saldırı
  .venv/bin/python scripts/demo.py --floor 2             # aynı saldırı, taban 2
  .venv/bin/python scripts/demo.py --attack elle         # saldırıyı ekrandan tuşla aç/kapa
  .venv/bin/python scripts/demo.py --attack sahte_parca --buffers 1   # v1'in tek tamponuyla karşılaştırma
  .venv/bin/python scripts/demo.py --no-screen           # ekransız; sonunda özet yazar
  sudo scripts/net_up.sh && sudo .venv/bin/python scripts/demo.py --mode netns   # gerçek ağ emülasyonu

Zaman çizelgesi (configs/demo.yaml, demo.timeline_s): 60 s saldırısız, 120 s saldırı, 120 s dönüş.
Zaman hızlandırılmıştır: stres senaryosu, T_s = 0,1 s, deadline 2 s.

Loopback modunda kayıp, gecikme ve hız sınırını aktarıcı (src/relay.py) uygular:
  sensör -> aktarıcı (127.0.0.1:relay) -> ağ geçidi (127.0.0.1:gateway)
netns modunda:  [sensor ns] sensör -> veth + netem -> [gateway ns] aktarıcı (yalnızca saldırgan) -> ağ geçidi
Kayıtlar: results/demo/<zaman>/ (sensor.jsonl, gateway.jsonl, relay.jsonl, ozet.json)
"""

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import demo, experiment  # noqa: E402

STARTUP_S = 3.0    # süreçlerin (liboqs, model) yüklenmesi için t0'dan önceki pay
GATEWAY_IP = "10.0.0.2"   # scripts/net_common.sh


@dataclass
class Running:
    run_dir: Path
    t0_ns: int
    timeline: demo.Timeline
    processes: dict
    info: dict

    def finished(self) -> bool:
        return self.processes["sensor"].poll() is not None

    def stop(self) -> None:
        for p in self.processes.values():
            if p.poll() is None:
                p.terminate()
        for p in self.processes.values():
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


def _start(module: str, args: list, run_dir: Path, wait_ready: bool, namespace: str | None = None
           ) -> subprocess.Popen:
    """Bileşeni başlatır; netns modunda kendi namespace'inde ("ip netns exec" komutu exec ile yerini
    Python'a bırakır, bu yüzden terminate() doğrudan bileşene gider)."""
    log = (run_dir / f"{module.split('.')[-1]}.out").open("w")
    prefix = ["ip", "netns", "exec", namespace] if namespace else []
    p = subprocess.Popen([*prefix, sys.executable, "-m", module, *map(str, args)], cwd=ROOT,
                         stdout=subprocess.PIPE if wait_ready else log, stderr=log, text=True)
    if wait_ready:
        # liboqs yüklenirken stdout'a bir uyarı basabilir; READY'ye kadar olan satırlar atlanır
        for line in p.stdout:
            if line.strip() == "READY":
                break
        else:
            raise RuntimeError(f"{module} başlamadı; ayrıntı: {run_dir}/{module.split('.')[-1]}.out")
    return p


def check_netns(suffix: str) -> None:
    """netns modu için: root mu, namespace'ler kurulu mu?"""
    if os.geteuid() != 0:
        raise SystemExit("netns modu root ister: sudo .venv/bin/python scripts/demo.py --mode netns")
    names = subprocess.run(["ip", "netns", "list"], capture_output=True, text=True).stdout.split()
    for ns in (f"sensor{suffix}", f"gateway{suffix}"):
        if ns not in names:
            raise SystemExit(f"{ns} namespace'i yok. Önce: sudo NET_SUFFIX={suffix} scripts/net_up.sh")


def launch(run_dir: Path, attack: str, floor: int, cap: float | None, hysteresis: bool,
           seed: int | None = None, port_offset: int = 0, config: Path = demo.CONFIG,
           buffers: int | None = None, mode: str = "loopback", net_suffix: str = "") -> Running:
    """Anahtarları üretir, aktarıcıyı, ağ geçidini ve sensörü başlatır.

    loopback: üçü de bu makinede, 127.0.0.1; kayıp, gecikme ve hızı aktarıcı uygular.
    netns:    sensör "sensor" namespace'inde, ağ geçidi ve aktarıcı "gateway"de; aradaki veth üzerinde
              netem (50 ms, 250 kbit/s, temel kayıp). Aktarıcı yalnızca saldırgandır.
    """
    cfg = demo.load_config(config)
    seed = cfg["seed"] if seed is None else seed
    tl = demo.timeline(cfg, attack)
    netns = mode == "netns"
    if netns:
        check_netns(net_suffix)
    run_dir.mkdir(parents=True, exist_ok=True)
    demo.make_keys(demo.Model(cfg), run_dir / "keys")
    ports = {k: v + port_offset for k, v in cfg["ports"].items()}
    if netns:   # netem'i temel koşula kur (kuyruk ve kayıp dizisi baştan başlar)
        experiment.net_script("net_set.sh", "--delay", f"{cfg['delay_ms']}ms", "--loss",
                              f"{cfg['base_loss_pct']:g}", "--rate", "250kbit", "--seed", str(seed),
                              suffix=net_suffix)
    t0 = time.monotonic_ns() + int(STARTUP_S * 1e9)
    common = ["--config", config, "--run-dir", run_dir, "--t0", t0]
    ns_s, ns_g = (f"sensor{net_suffix}", f"gateway{net_suffix}") if netns else (None, None)
    processes = {}
    try:
        processes["relay"] = _start("src.relay", [
            *common, "--attack", attack, "--port-offset", port_offset, "--seed", seed, "--mode", mode,
            "--bind", "0.0.0.0" if netns else "127.0.0.1",
            # "=" ile: ek "-w0" gibi tireyle başlar; ayrı yazılırsa argparse onu seçenek sanır
            f"--net-suffix={net_suffix}"], run_dir, True, ns_g)
        processes["gateway"] = _start("src.demo_gateway", [
            *common, "--floor", floor, "--port-offset", port_offset,
            *(["--buffers", buffers] if buffers else [])], run_dir, True, ns_g)
        processes["sensor"] = _start("src.demo_sensor", [
            *common, "--floor", floor, "--cap", "yok" if cap is None else cap,
            "--hysteresis", "on" if hysteresis else "off", "--duration", tl.total_s,
            "--gateway", GATEWAY_IP if netns else "127.0.0.1", "--port", ports["relay"],
            "--bind", "0.0.0.0" if netns else "127.0.0.1", "--seed", seed], run_dir, False, ns_s)
    except BaseException:
        for p in processes.values():       # yarım kalan başlatmada açık süreç bırakma
            p.kill()
        if netns:
            experiment.net_script("net_set.sh", "--clear", suffix=net_suffix)
        raise
    info = {"mode": mode, "attack": attack, "floor": floor, "cap_multiple": cap,
            "hysteresis": hysteresis, "seed": seed, "port_offset": port_offset, "net_suffix": net_suffix,
            "hysteresis_cfg": cfg["hysteresis"], "buffers": buffers or cfg["reassembly_buffers"]}
    (run_dir / "kosu.json").write_text(json.dumps(info, ensure_ascii=False, indent=1))
    return Running(run_dir, t0, tl, processes, info)


def finish(r: Running) -> dict:
    """Süreçleri durdurur, netem'i temizler, özeti ozet.json'a yazar ve döndürür."""
    r.stop()
    summary = {**r.info, **demo.summarize(r.run_dir, r.timeline, r.info["floor"])}
    (r.run_dir / "ozet.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    if r.info["mode"] == "netns":
        experiment.net_script("net_set.sh", "--clear", suffix=r.info["net_suffix"])
        give_back(r.run_dir)
    return summary


def give_back(path: Path) -> None:
    """sudo ile yazılan dosyaları sudo'yu çağıran kullanıcıya geri ver."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid is None:
        return
    for p in [path, *path.rglob("*")]:
        os.chown(p, int(uid), int(gid))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--floor", type=int, choices=[1, 2, 3])
    parser.add_argument("--cap", help="enerji sınırı katı ya da 'yok' (varsayılan: config)")
    parser.add_argument("--hysteresis", choices=["on", "off"], default="on")
    parser.add_argument("--attack", default="surekli", help="surekli, darbeli, hedefli, yok ya da elle")
    parser.add_argument("--no-screen", action="store_true")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--config", type=Path, default=demo.CONFIG)
    parser.add_argument("--buffers", type=int, help="ağ geçidinin birleştirici tamponu (1: v1 davranışı)")
    parser.add_argument("--port-offset", type=int, default=0, help="aynı anda birden çok koşu için")
    parser.add_argument("--mode", choices=["loopback", "netns"], default="loopback",
                        help="netns: sudo ve scripts/net_up.sh gerekir")
    parser.add_argument("--net-suffix", default="", help="netns: namespace adı eki (NET_SUFFIX)")
    args = parser.parse_args()
    cfg = demo.load_config(args.config)
    if args.attack not in (*cfg["attacks"], "yok", "elle"):
        parser.error(f"bilinmeyen saldırı: {args.attack}")
    floor = args.floor or cfg["floor"]
    cap = cfg["energy_cap_multiple"] if args.cap is None else (None if args.cap == "yok" else float(args.cap))
    run_dir = args.run_dir or ROOT / "results" / "demo" / datetime.now().strftime("%Y%m%d-%H%M%S")

    r = launch(run_dir, args.attack, floor, cap, args.hysteresis == "on", args.seed, config=args.config,
               buffers=args.buffers, port_offset=args.port_offset, mode=args.mode, net_suffix=args.net_suffix)
    try:
        if args.no_screen:
            print(f"Koşu: {run_dir} ({r.timeline.total_s:.0f} s)")
            while not r.finished():
                time.sleep(1)
        else:
            from scripts import demo_screen
            demo_screen.show(r)
    finally:
        summary = finish(r)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
