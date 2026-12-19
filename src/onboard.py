"""Analitik seçicinin sensör sürümü (firmware/selector/model.c) için yardımcılar.

- to_header: cihaz ve senaryo ayarlarından firmware/selector/model_data.h'yi üretir.
- build_host / Host: C kodunu bilgisayar için derleyip Python'dan çağırır (doğrulama için).
"""

import ctypes
import subprocess
from pathlib import Path

from src.config import LOWER_HEADER_BYTES
from src.device import Device
from src.protocol import ACK_BYTES, ALG_IDS, HEADER_BYTES
from src.selector import Settings

SELECTOR_DIR = Path(__file__).resolve().parent.parent / "firmware" / "selector"


def implementations(dev: Device):
    """selector.candidates ile aynı sıra: önce uygulama, sonra B. Ed25519 (kategori 0) yok."""
    return [i for i in dev.implementations if i.nist_category > 0]


def candidates(dev: Device, settings: Settings) -> list[tuple]:
    """C'deki aday sırası: indeks = uygulama sırası * B sayısı + B sırası."""
    return [(impl, b) for impl in implementations(dev) for b in settings.batches]


def to_header(dev: Device, settings: Settings) -> str:
    link = settings.link
    lines = ["/* src/onboard.py üretti (scripts/onboard_model.py); elle değiştirmeyin. */",
             "#include <stdint.h>",
             f"#define READING_BYTES {link['reading_bytes']}u",
             f"#define MAX_ATTEMPTS {link['max_attempts']}",
             f"#define RATE_KBIT {float(link['rate_kbit'])}f",
             f"#define TIMEOUT_MARGIN_MS {float(link['timeout_margin_ms'])}f",
             f"#define HEADER_BYTES {HEADER_BYTES}u",
             f"#define ACK_BYTES {ACK_BYTES}u",
             f"#define LOWER_HEADER_BYTES {LOWER_HEADER_BYTES}u   /* Ethernet+IP+UDP (emülasyon) */",
             f"#define PHY_BYTES {dev.phy_bytes}u",
             f"#define MAC_BYTES {dev.mac_bytes}u",
             f"#define FRAG_FIRST_BYTES {dev.frag_first}u",
             f"#define FRAG_NEXT_BYTES {dev.frag_next}u",
             f"#define ACK_AIR_BYTES {dev.ack_radio_bytes}u",
             f"#define TX_BYTE_UJ {dev.tx_byte_uj!r}f",
             f"#define RX_BYTE_UJ {dev.rx_byte_uj!r}f",
             f"#define MIN_SUCCESS {settings.min_success!r}f",
             f"#define MIN_ON_TIME {settings.min_on_time!r}f",
             "typedef struct {",
             "    uint8_t algorithm_id, nist_category;",
             "    uint16_t signature_bytes, signature_max_bytes;",
             "    uint32_t sign_stack_bytes;",
             "    float sign_ms, verify_ms, sign_uj;",
             "} implementation;",
             "static const implementation IMPLEMENTATIONS[] = {"]
    for impl in implementations(dev):
        if impl.signature_sizes and len(impl.signature_sizes) > 1:
            raise ValueError(f"{impl.label}: değişken uzunluklu imza C sürümünde yok")
        if impl.sign_stack_bytes is None:
            raise ValueError(f"{impl.label}: stack bilinmiyor")
        lines.append(f"    {{{ALG_IDS[impl.algorithm]}, {impl.nist_category}, {impl.signature_bytes}, "
                     f"{impl.signature_max_bytes}, {impl.sign_stack_bytes}, {impl.sign_ms!r}f, "
                     f"{impl.gateway_verify_ms!r}f, {impl.sign_cycles * dev.cycle_uj!r}f}},"
                     f"  /* {impl.label} */")
    lines += ["};",
              f"static const uint8_t BATCHES[] = {{{', '.join(map(str, settings.batches))}}};",
              "#define BATCH_COUNT (sizeof BATCHES / sizeof BATCHES[0])",
              "#define CANDIDATE_COUNT (sizeof IMPLEMENTATIONS / sizeof IMPLEMENTATIONS[0] * BATCH_COUNT)"]
    return "\n".join(lines) + "\n"


class Condition(ctypes.Structure):
    _fields_ = [("loss", ctypes.c_float), ("delay_ms", ctypes.c_float),
                ("fragment", ctypes.c_uint16), ("interval_ms", ctypes.c_float),
                ("deadline_ms", ctypes.c_float), ("ram_kb", ctypes.c_uint16),
                ("floor", ctypes.c_uint8)]


class Samples(ctypes.Structure):
    _fields_ = [("runs", ctypes.c_uint16), ("messages", ctypes.c_uint16)]


class Counters(ctypes.Structure):
    _fields_ = [("evaluated", ctypes.c_uint32), ("mc_runs", ctypes.c_uint32),
                ("samples", ctypes.c_uint32)]


def build_host(header: str, out_dir: Path) -> Path:
    """model.c'yi verilen başlıkla bilgisayar için paylaşımlı kütüphane olarak derler."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "model_data.h").write_text(header)
    library = out_dir / "model.so"
    # -ffp-contract=off: çarpma+toplama birleştirilmesin, sonuç derleyiciden bağımsız kalsın
    subprocess.run(["cc", "-O2", "-ffp-contract=off", "-shared", "-fPIC", f"-I{out_dir}",
                    f"-I{SELECTOR_DIR}", "-o", str(library), str(SELECTOR_DIR / "model.c")],
                   check=True)
    return library


class Host:
    """Derlenmiş C seçicisi. select(...) -> (aday indeksi ya da -1, sayaçlar, enerji µJ)."""

    def __init__(self, library: Path):
        self.function = ctypes.CDLL(str(library)).model_select
        self.function.restype = ctypes.c_int
        self.function.argtypes = [ctypes.POINTER(Condition), Samples, ctypes.POINTER(Counters),
                                  ctypes.POINTER(ctypes.c_float)]

    def select(self, loss_pct, delay_ms, fragment, interval_ms, deadline_ms, ram_kb, floor,
               runs, messages):
        cond = Condition(loss_pct / 100, delay_ms, fragment, interval_ms, deadline_ms, ram_kb, floor)
        count, energy = Counters(), ctypes.c_float(0)
        index = self.function(ctypes.byref(cond), Samples(runs, messages), ctypes.byref(count),
                              ctypes.byref(energy))
        return index, count, energy.value
