"""Karar ağacı: tam sayı tablo ve C kodu, eğitilen ağaçla aynı kararı vermeli."""

import ctypes
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src import protocol, tree

ROOT = Path(__file__).resolve().parent.parent
LABELS = ["yok", "ML-DSA-44 B=10", "Falcon-padded-512 B=5"]


def random_rows(rng, count):
    return np.column_stack([rng.integers(0, 2001, count), rng.integers(10, 201, count),
                            rng.integers(50, 99, count), rng.choice([100, 1000, 10000, 60000], count),
                            rng.choice([16, 64, 128], count)])


def trained():
    rng = np.random.default_rng(1)
    x = random_rows(rng, 2000)
    y = np.array(LABELS)[np.where(x[:, 0] > 1000, 0, np.where(x[:, 4] * 10 + x[:, 1] < 400, 1, 2))]
    return tree.train(x, y, 4, 5, 0), rng


def test_table_equals_model():
    model, rng = trained()
    table = tree.to_table(model, 4)
    x = random_rows(rng, 3000)
    assert [table.predict(r) for r in x] == list(model.predict(x))
    assert table.data_bytes == 15 * 3 + 16


def test_label_round_trip():
    assert tree.parse("Falcon-padded-512 B=5") == ("Falcon-padded-512", 5)
    assert tree.parse(tree.label(None)) is None


@pytest.mark.skipif(not shutil.which("cc"), reason="C derleyicisi yok")
def test_c_code_equals_table(tmp_path):
    """Aynı C kaynağı bilgisayarda derlenir ve Python tablosuyla karşılaştırılır."""
    model, rng = trained()
    table = tree.to_table(model, 4)
    for name in ("select.c", "select.h"):
        shutil.copy(ROOT / "firmware/selector" / name, tmp_path)
    (tmp_path / "tree_data.h").write_text(tree.to_header({1: table, 2: table, 3: table},
                                                         protocol.ALG_IDS))
    subprocess.run(["cc", "-shared", "-fPIC", "-o", tmp_path / "select.so", tmp_path / "select.c"],
                   check=True)
    select = ctypes.CDLL(str(tmp_path / "select.so")).select_choice
    select.restype = ctypes.c_uint8
    names = {v: k for k, v in protocol.ALG_IDS.items()}
    for row in random_rows(rng, 500):
        code = select((ctypes.c_uint16 * 5)(*map(int, row)), ctypes.c_uint8(1))
        text = f"{names[code // 32]} B={code % 32}" if code else tree.NONE
        assert text == table.predict(row)
