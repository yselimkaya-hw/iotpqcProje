"""Tek bir yapılandırmayı namespace'ler içinde çalıştırır.

Hem scripts/run_experiment.py (tek deney) hem scripts/run_grid.py (paralel ızgara) kullanır.
"""

import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from src import signatures
from src.config import Config, dump
from src.sensor import write_csv

ROOT = Path(__file__).resolve().parent.parent


def net_script(name: str, *args: str, suffix: str = "") -> None:
    """scripts/ altındaki bir ağ scriptini çalıştırır; hata olursa mesajıyla birlikte bildirir."""
    result = subprocess.run([str(ROOT / "scripts" / name), *args], capture_output=True, text=True,
                            env={**os.environ, "NET_SUFFIX": suffix})
    if result.returncode != 0:
        raise RuntimeError(f"{name}: {result.stderr.strip()}")


def set_network(cfg: Config, suffix: str = "") -> None:
    if cfg.delay_ms == cfg.loss_pct == cfg.rate_kbit == 0:
        args = ["--clear"]   # kısıt yoksa netem hiç kurulmaz
    else:
        args = ["--delay", f"{cfg.delay_ms}ms", "--loss", str(cfg.loss_pct),
                "--rate", f"{cfg.rate_kbit}kbit" if cfg.rate_kbit else "none",
                "--seed", str(cfg.seed)]
    net_script("net_set.sh", *args, suffix=suffix)


def run(cfg: Config, out_dir: Path, suffix: str = "") -> None:
    """Deneyi çalıştırır ve messages, readings, gateway CSV'leri ile config.toml'u yazar."""
    config_path = out_dir / "config.toml"
    config_path.write_text(dump(cfg))
    set_network(cfg, suffix)
    try:
        _run_processes(cfg, config_path, out_dir, suffix)
    finally:
        net_script("net_set.sh", "--clear", suffix=suffix)
    write_csv(out_dir / "messages.csv", add_receiver_results(
        read_csv(out_dir / "messages.csv"), read_csv(out_dir / "gateway.csv")))


def _run_processes(cfg: Config, config_path: Path, out_dir: Path, suffix: str) -> None:
    """Alıcıyı ve göndereni kendi namespace'lerinde çalıştırır."""
    def command(namespace: str, *args: str) -> list[str]:
        return ["ip", "netns", "exec", namespace + suffix, sys.executable, "-B", "-m", *args,
                "--config", str(config_path)]

    # Anahtarlar yalnızca bu deney için üretilir; geçici klasör sonunda silinir.
    with tempfile.TemporaryDirectory() as tmp:
        public_path, secret_path = Path(tmp, "public.key"), Path(tmp, "secret.key")
        public_key, secret_key = signatures.keygen(cfg.algorithm)
        public_path.write_bytes(public_key)
        secret_path.write_bytes(secret_key)

        # start_new_session: Ctrl-C çocuklara gitmesin, kapatmayı bu program yönetsin.
        receiver = subprocess.Popen(
            command("gateway", "src.gateway", "--public-key", str(public_path),
                    "--out", str(out_dir / "gateway.csv")),
            cwd=ROOT, stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            # Soket açılmadan gönderime başlama, yoksa ilk parçalar kaybolur.
            if not any(line.strip() == "READY" for line in receiver.stdout):
                raise RuntimeError("gateway başlatılamadı")
            subprocess.run(
                command("sensor", "src.sensor", "--secret-key", str(secret_path),
                        "--out-dir", str(out_dir)),
                cwd=ROOT, check=True, stdout=subprocess.DEVNULL, start_new_session=True)
        finally:
            receiver.terminate()
            receiver.wait()
            receiver.stdout.close()


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def add_receiver_results(messages: list[dict], received: list[dict]) -> list[dict]:
    """Alıcının doğrulama sonucunu mesaj satırlarına ekler.

    receiver_valid boşsa alıcı mesajı hiç tamamlayamamıştır. success=False iken
    receiver_valid=True ise mesaj ulaşmış, ama bütün ACK'ler kaybolmuştur.
    """
    by_id: dict[str, list[dict]] = {}
    for row in received:
        by_id.setdefault(row["msg_id"], []).append(row)
    for m in messages:
        rows = by_id.get(m["msg_id"], [])
        m["receiver_completions"] = len(rows)
        m["receiver_valid"] = any(r["valid"] == "True" for r in rows) if rows else ""
        m["verify_ms"] = rows[0]["verify_ms"] if rows else ""
    return messages


def give_to_user(*paths: Path) -> None:
    """sudo ile yazılan dosyalar root'a değil asıl kullanıcıya ait olsun."""
    if "SUDO_UID" in os.environ:
        for path in paths:
            os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
