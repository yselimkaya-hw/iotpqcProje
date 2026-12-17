#!/usr/bin/env python3
"""Cortex-M4 bellek ölçümü: QEMU'da stack, linker map'ten flash ve statik RAM (sudo gerekmez).

Kullanım:
    firmware/bench/fetch.sh                        # pqm4 kaynakları (bir kez)
    .venv/bin/python scripts/measure_firmware.py

Çıktılar:
    results/firmware_memory.csv     uygulama x işlem: stack, pqm4 değeri, fark; flash ve statik RAM
    results/firmware_receiver.csv   "alıcı da kısıtlı cihaz" senaryosu: doğrulama için gereken RAM

Zaman ölçülmez: QEMU komutları gerçek işlemcinin hızında çalıştırmaz.
"""

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import device, experiment, selector  # noqa: E402
from src.model.analytic import fragments  # noqa: E402
from src.protocol import HEADER_BYTES  # noqa: E402

BENCH = ROOT / "firmware" / "bench"
# derleme klasörü -> (device.yaml'daki algoritma, uygulama, pqm4'teki ad)
SCHEMES = {
    "falcon-padded-512_m4f": ("Falcon-padded-512", "m4f", "fndsa_provisional-512"),
    "ml-dsa-44_m4f": ("ML-DSA-44", "m4f", "ml-dsa-44"),
    "ml-dsa-44_m4fstack": ("ML-DSA-44", "m4fstack", "ml-dsa-44"),
    "ml-dsa-65_m4fstack": ("ML-DSA-65", "m4fstack", "ml-dsa-65"),
}
RECEIVER_FRAGMENT = 98   # alıcı tablosundaki parça boyutu


def run_qemu(scheme: str) -> dict[str, str]:
    """olcum.elf'i çalıştırır; "ad değer" satırlarını sözlüğe çevirir."""
    # QEMU, semihosting çıktısını stderr'e yazar
    out = subprocess.run(["qemu-system-arm", "-M", "mps2-an386", "-nographic", "-semihosting",
                          "-kernel", BENCH / "build" / scheme / "olcum.elf"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         timeout=300, stdin=subprocess.DEVNULL)
    if out.returncode:
        raise RuntimeError(f"{scheme}: QEMU hata verdi: {out.stdout[-200:]}")
    return dict(line.split(" ", 1) for line in out.stdout.splitlines() if " " in line)


def read_map(text: str) -> tuple[int, int]:
    """Linker map'ten algoritmaya ait (flash, statik RAM) byte'ları.

    Yalnızca algoritmanın ve SHA-3'ün nesne dosyaları (obj/ klasörü) sayılır; ölçüm programı,
    başlangıç kodu ve memcpy gibi yardımcılar sayılmaz. .data hem flash'ta (ilk değer) hem RAM'dedir.
    """
    body = text.split("Linker script and memory map", 1)[1]   # öncesi: atılan bölümler
    flash = ram = 0
    for name, size, path in re.findall(
            r"^ (\.\S+)\s+0x[0-9a-f]+\s+0x([0-9a-f]+)\s+(\S+)$", body, re.MULTILINE):
        if "/obj/" not in path:
            continue
        size = int(size, 16)
        if name.startswith((".text", ".rodata", ".data")):
            flash += size
        if name.startswith((".data", ".bss")):
            ram += size
    return flash, ram


def pqm4_stacks() -> dict[tuple[str, str], tuple[int, int]]:
    """pqm4 benchmarks.csv: (algoritma, uygulama) -> (imzalama, doğrulama) stack byte'ı."""
    rows = list(csv.reader((BENCH / "deps" / "pqm4" / "benchmarks.csv").open()))
    start = next(i for i, r in enumerate(rows) if r[2:5] == ["Key Generation [bytes]", "Sign [bytes]",
                                                             "Verify [bytes]"])
    out = {}
    for r in rows[start + 1:]:
        if len(r) < 5 or not r[2].isdigit():
            break
        out[r[0], r[1]] = int(r[3]), int(r[4])
    return out


def verify_with_liboqs(algorithm: str, values: dict) -> bool | None:
    """Cihazın ürettiği ilk imzayı ağ geçidinin kullandığı kütüphaneyle doğrular.

    Yalnızca ML-DSA: FN-DSA'nın geçici sürümü mesajı Falcon'dan farklı özetler, liboqs'un Falcon'u
    ile karşılıklı çalışması beklenmez.
    """
    if not algorithm.startswith("ML-DSA"):
        return None
    import oqs
    pk, sm = bytes.fromhex(values["pk"]), bytes.fromhex(values["sm"])
    split = int(values["signature_bytes"])            # ML-DSA'da sm = imza | mesaj
    with oqs.Signature(algorithm) as verifier:
        return verifier.verify(sm[split:], sm[:split], pk)


def receiver_ram(verify_stack: int, static: int, signature: int, public_key: int, batch: int,
                 reading_bytes: int) -> dict:
    """Kısıtlı alıcının bir mesaj için ihtiyacı. Mesaj, birleştirildiği yerde doğrulanır."""
    message = batch * reading_bytes + signature
    n = fragments(batch, reading_bytes, signature, RECEIVER_FRAGMENT)
    buffer = message + (n + 7) // 8                   # birleştirme tamponu + gelen parça bitleri
    packet = HEADER_BYTES + RECEIVER_FRAGMENT         # radyodan okunan parça
    return {"batch": batch, "fragments": n, "reassembly_bytes": buffer, "packet_bytes": packet,
            "total_bytes": verify_stack + static + buffer + packet,
            "total_with_public_key_bytes": verify_stack + static + buffer + packet + public_key}


def main() -> None:
    if not (BENCH / "deps" / "pqm4").is_dir():
        sys.exit("HATA: önce firmware/bench/fetch.sh çalıştırılmalı.")
    make = subprocess.run(["make", "-k", "-j4"], cwd=BENCH, capture_output=True, text=True)
    dev, settings, reference = device.load(), selector.load_settings(), pqm4_stacks()
    memory, receiver, changed = [], [], []
    for scheme, (algorithm, name, pqm4_name) in SCHEMES.items():
        try:
            values = run_qemu(scheme)
            maps = {role: read_map((BENCH / "build" / scheme / f"{role}.map").read_text())
                    for role in ("imza", "dogrula")}
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
            print(f"ATLANDI {scheme}: {error}\n{make.stderr[-500:]}")
            continue
        total = int(values["signatures"])
        if not int(values["verified"]) == int(values["rejected"]) == total:
            sys.exit(f"HATA: {scheme} imzaları doğru çalışmıyor: {values}")
        interop = verify_with_liboqs(algorithm, values)
        if interop is False:
            sys.exit(f"HATA: {scheme} imzasını liboqs kabul etmedi")
        for role, operation, expected in zip(("imza", "dogrula"), ("sign", "verify"),
                                             reference[pqm4_name, name]):
            stack = int(values[f"{operation}_stack"])
            flash, static = maps[role]
            memory.append({"algorithm": algorithm, "implementation": name, "operation": operation,
                           "stack_bytes": stack, "pqm4_stack_bytes": expected,
                           "difference_bytes": stack - expected,
                           "difference_pct": round(100 * (stack / expected - 1), 2),
                           "flash_bytes": flash, "static_ram_bytes": static, "signatures": total,
                           "liboqs_accepts": "" if interop is None else interop})
        for batch in settings.batches:
            receiver.append({"algorithm": algorithm, "implementation": name,
                             "verify_stack_bytes": int(values["verify_stack"]),
                             "public_key_bytes": int(values["public_key_bytes"]),
                             **receiver_ram(int(values["verify_stack"]), maps["dogrula"][1],
                                            int(values["signature_bytes"]),
                                            int(values["public_key_bytes"]), batch,
                                            settings.link["reading_bytes"])})
        # Ölçülen stack kullanılsa seçicinin "RAM'e sığar" kararı değişir miydi?
        impl = next(i for i in dev.implementations if (i.algorithm, i.name) == (algorithm, name))
        delta = int(values["sign_stack"]) - impl.sign_stack_bytes
        for batch in settings.batches:
            for cond in {c.fragment_bytes for c in settings.conditions}:
                need = dev.ram_bytes(impl, batch, settings.link["reading_bytes"], cond)
                changed += [(scheme, batch, cond, kb) for kb in settings.ram_budgets_kb
                            if (need <= kb * 1024) != (need + delta <= kb * 1024)]
    experiment.write_csv(ROOT / "results" / "firmware_memory.csv", memory)
    experiment.write_csv(ROOT / "results" / "firmware_receiver.csv", receiver)

    print(f"{'':<28}{'işlem':<8}{'stack':>7}{'pqm4':>7}{'fark':>6}{'flash':>8}{'statik RAM':>12}{'liboqs':>8}")
    for r in memory:
        print(f"{r['algorithm'] + ' ' + r['implementation']:<28}{r['operation']:<8}{r['stack_bytes']:>7}"
              f"{r['pqm4_stack_bytes']:>7}{r['difference_bytes']:>6}{r['flash_bytes']:>8}"
              f"{r['static_ram_bytes']:>12}{str(r['liboqs_accepts']):>8}")
    print(f"\nKısıtlı alıcı, f = {RECEIVER_FRAGMENT}: toplam RAM (byte), açık anahtar hariç / dahil")
    for r in receiver:
        print(f"{r['algorithm'] + ' ' + r['implementation']:<28}B={r['batch']:<4}n={r['fragments']:<4}"
              f"stack {r['verify_stack_bytes']:>5} + birleştirme {r['reassembly_bytes']:>5}"
              f" -> {r['total_bytes']:>6} / {r['total_with_public_key_bytes']:>6}")
    print(f"\nÖlçülen stack'le RAM kararı değişen durum: {len(changed)} {changed or ''}")


if __name__ == "__main__":
    main()
