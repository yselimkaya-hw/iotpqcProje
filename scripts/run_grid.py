#!/usr/bin/env python3
"""Ölçüm ızgarasını paralel çalıştırır. Yarıda kesilirse aynı komutla kaldığı yerden devam eder.

Kullanım:
    .venv/bin/python scripts/run_grid.py --dry-run     # sayı ve süre tahmini, hiçbir şey çalıştırmaz
    sudo .venv/bin/python scripts/run_grid.py          # çalıştır ya da devam et

net_up.sh gerekmez: her işçi kendi namespace çiftini (sensor-w0/gateway-w0, ...) kurar ve kaldırır.
Her yapılandırma data/raw/<ad>/ klasörüne yazılır.
"""

import argparse
import fcntl
import os
import queue
import random
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True   # sudo ile root'a ait __pycache__ bırakma

from scripts.summarize import write_summary  # noqa: E402
from src import config, experiment, grid  # noqa: E402

TMP_PREFIX = ".tmp-"   # yarım kalan ölçümler; tamamlanmış sayılmaz
MAX_FAILURES = 10      # bu kadar hata sistematik bir soruna işaret eder: dur


def pending_configs(g: grid.Grid, raw_dir: Path) -> list[str]:
    """Henüz tamamlanmamış yapılandırmalar, sabit seed ile karıştırılmış sırada.

    Karışık sıra: yarıda kesilse bile ızgaranın her bölgesinden veri olur ve bilgisayarın
    zamanla değişen yükü tek bir algoritmaya denk gelmez.
    """
    pending = []
    for name, cfg in g.configs.items():
        done = raw_dir / name
        if not done.is_dir():
            pending.append(name)
        elif config.load(done / "config.toml") != cfg:
            raise ValueError(f"{done} farklı parametrelerle ölçülmüş. Eski ve yeni sonuçlar "
                             "karışmasın diye durdum: eski klasörü taşıyın ya da --raw ile "
                             "başka bir klasör verin.")
    random.Random(g.seed).shuffle(pending)
    return pending


def measure(name: str, cfg: config.Config, raw_dir: Path, suffix: str) -> None:
    """Önce geçici klasöre yazar, bitince taşır: data/raw/<ad> varsa ölçüm tamdır."""
    tmp = raw_dir / (TMP_PREFIX + name)
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    experiment.run(cfg, tmp, suffix)
    experiment.give_to_user(tmp, *tmp.iterdir())
    tmp.rename(raw_dir / name)


def stop_processes(suffix: str) -> None:
    """Bu işçinin namespace'lerinde çalışan süreçleri kapatır (yalnızca kendi başlattıklarımız)."""
    for role in ("sensor", "gateway"):
        result = subprocess.run(["ip", "netns", "pids", role + suffix],
                                capture_output=True, text=True)
        for pid in result.stdout.split():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except ProcessLookupError:
                pass


def run_all(g: grid.Grid, names: list[str], raw_dir: Path, workers: int) -> int:
    """Bekleyen yapılandırmaları çalıştırır; hata sayısını döndürür."""
    suffixes = [f"-w{i}" for i in range(workers)]
    free: queue.Queue[str] = queue.Queue()   # boştaki namespace çiftleri
    stopping = threading.Event()

    def job(name: str) -> None:
        if stopping.is_set():
            return
        suffix = free.get()
        try:
            measure(name, g.configs[name], raw_dir, suffix)
        finally:
            free.put(suffix)

    estimates = {name: grid.estimate_seconds(g.configs[name]) for name in names}
    total, finished, failures, started = sum(estimates.values()), 0.0, 0, time.monotonic()
    pool = ThreadPoolExecutor(workers)
    futures = {}
    try:
        for suffix in suffixes:   # önceki çalıştırma çöktüyse kalanları temizle, yeniden kur
            stop_processes(suffix)
            experiment.net_script("net_down.sh", suffix=suffix)
            experiment.net_script("net_up.sh", suffix=suffix)
            free.put(suffix)
        futures = {pool.submit(job, name): name for name in names}
        for i, future in enumerate(as_completed(futures), 1):
            name = futures[future]
            finished += estimates[name]
            elapsed = time.monotonic() - started
            remaining = elapsed * (total - finished) / finished
            error = future.exception()
            print(f"[{i}/{len(names)}] {'HATA ' if error else ''}{name}  "
                  f"geçen {elapsed / 60:.0f} dk, kalan ~{remaining / 60:.0f} dk", flush=True)
            if error:
                failures += 1
                print(f"    {error}", flush=True)
                if failures >= MAX_FAILURES:
                    print("Çok fazla hata, durduruluyor.")
                    break
    finally:
        # Buraya normal bitişte, Ctrl-C'de ve hatada gelinir. İkinci Ctrl-C temizliği bölmesin.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        stopping.set()
        while not all(f.done() for f in futures):
            for suffix in suffixes:
                stop_processes(suffix)
            time.sleep(0.2)
        pool.shutdown()
        for suffix in suffixes:
            experiment.net_script("net_down.sh", suffix=suffix)
        for tmp in raw_dir.glob(TMP_PREFIX + "*"):
            shutil.rmtree(tmp)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Ölçüm ızgarasını paralel çalıştırır")
    parser.add_argument("--grid", type=Path, default=ROOT / "configs" / "grid.yaml")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "grid_summary.csv")
    parser.add_argument("--workers", type=int, default=8, help="aynı anda çalışan yapılandırma")
    parser.add_argument("--limit", type=int, help="yalnızca ilk N bekleyen yapılandırma (deneme için)")
    parser.add_argument("--dry-run", action="store_true", help="yalnızca sayı ve süre tahmini")
    args = parser.parse_args()
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--workers ve --limit en az 1 olmalı")

    g = grid.load(args.grid)
    raw_dir = args.raw.resolve()
    try:
        names = pending_configs(g, raw_dir)
    except ValueError as error:
        sys.exit(f"HATA: {error}")
    print(f"Izgara: {len(g.configs)} yapılandırma, {len(g.configs) - len(names)} tamamlanmış, "
          f"{len(names)} bekliyor")
    names = names[:args.limit]
    estimates = [grid.estimate_seconds(g.configs[name]) for name in names]
    # Paralelde süre, en uzun tek yapılandırmanın altına inemez.
    hours = max(sum(estimates) / args.workers, max(estimates, default=0)) / 3600
    print(f"Çalıştırılacak: {len(names)}, tahmini süre {hours:.1f} saat ({args.workers} paralel), "
          f"tek tek {sum(estimates) / 3600:.1f} saat")
    if args.dry_run:
        return 0
    if os.geteuid() != 0:
        sys.exit("HATA: root yetkisi gerekli: sudo .venv/bin/python scripts/run_grid.py")

    raw_dir.mkdir(parents=True, exist_ok=True)
    experiment.give_to_user(raw_dir)
    failures = 0
    if names:
        # Terminal kapanır ya da süreç sonlandırılırsa da Ctrl-C gibi temiz kapan.
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.default_int_handler)
        with open("/run/iotpqc-grid.lock", "w") as lock:   # aynı anda iki koşucu çalışmasın
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                sys.exit("HATA: başka bir run_grid.py zaten çalışıyor.")
            try:
                failures = run_all(g, names, raw_dir, args.workers)
            except KeyboardInterrupt:
                print("\nDurduruldu. Devam etmek için aynı komutu tekrar çalıştırın.")
                return 130
    write_summary(g, raw_dir, args.out, g.deadline_ms)
    if failures:
        print(f"{failures} yapılandırma hata verdi; aynı komut onları yeniden dener.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
