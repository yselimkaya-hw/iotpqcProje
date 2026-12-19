"""Makale grafiklerinin ortak görünümü."""

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402

INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
WIDTH = 7.16   # inç, çift sütun
# Algoritma renkleri sabittir: seçim değişse de aynı algoritma hep aynı renktedir.
ALGORITHM_COLOR = {"Falcon-padded-512": "#257de0", "Falcon-512": "#8cc0f7",
                   "ML-DSA-44": "#f47230", "ML-DSA-65": "#00b894",
                   "SLH-DSA-SHA2-128s": "#f2a600", "Ed25519": "#ee7fac"}
NONE_COLOR = "#ececec"

plt.rcParams.update({
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8, "legend.fontsize": 7.5,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "pdf.fonttype": 42,   # yazı tipi gömülü
    "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.edgecolor": "#c2c2c2", "axes.linewidth": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.5,
    "axes.axisbelow": True, "xtick.major.size": 2, "ytick.major.size": 2, "hatch.linewidth": 0.4,
})


PNG_DPI = 300   # Word/ODT raporu için aynı şeklin raster kopyası


def save(fig, path) -> None:
    """Şekli PDF olarak, yanına da aynı adla 300 dpi PNG olarak kaydeder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    fig.savefig(path.with_suffix(".png"), dpi=PNG_DPI)
    plt.close(fig)
