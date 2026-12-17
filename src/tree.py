"""Küçük ML seçici: analitik modelin seçimini taklit eden karar ağacı ve C tablosuna çevrimi.

Ağaç her güvenlik tabanı için ayrı eğitilir. Taban bir güvenlik politikasıdır; ölçülen ağ
koşulundan öğrenilen bir değere bağlı olmamalıdır.

Girdiler sensörde tutulacağı gibi tam sayıdır. Eğitim de bu tam sayılarla yapılır, bu yüzden
eşikleri tam sayıya yuvarlamak hiçbir kararı değiştirmez.
"""

import math
from dataclasses import dataclass

import numpy as np
from sklearn.tree import DecisionTreeClassifier

from src.selector import Candidate, Condition, Scenario

FEATURES = ["loss_centi_pct", "delay_ms", "fragment_bytes", "interval_ms", "ram_kb"]
NONE = "yok"             # uygun seçenek yok
ALWAYS = 0xFFFF          # bu eşik her zaman "sol" demektir (erken biten dalları doldurmak için)


def features(scenario: Scenario, cond: Condition, ram_kb: int) -> list[int]:
    return [round(100 * cond.loss_pct), round(cond.delay_ms), cond.fragment_bytes,
            round(scenario.interval_ms), ram_kb]


def label(c: Candidate | None) -> str:
    return f"{c.impl.algorithm} B={c.batch}" if c else NONE


def parse(text: str) -> tuple[str, int] | None:
    """Etiketi (algoritma, B) çiftine çevirir; "yok" ise None."""
    if text == NONE:
        return None
    algorithm, batch = text.split(" B=")
    return algorithm, int(batch)


def train(x: np.ndarray, y: np.ndarray, depth: int, min_leaf: int, seed: int):
    return DecisionTreeClassifier(max_depth=depth, min_samples_leaf=min_leaf,
                                  random_state=seed).fit(x, y)


@dataclass(frozen=True)
class Table:
    """Derinliği sabit tam ikili ağaç: i. düğümün çocukları 2i+1 ve 2i+2 (işaretçi gerekmez)."""
    depth: int
    nodes: tuple[tuple[int, int], ...]   # (girdi numarası, eşik): girdi <= eşik ise sola
    leaves: tuple[str, ...]

    @property
    def data_bytes(self) -> int:
        return 3 * len(self.nodes) + len(self.leaves)   # düğüm 1+2 byte, yaprak 1 byte

    def predict(self, row) -> str:
        i = 0
        for _ in range(self.depth):
            feature, threshold = self.nodes[i]
            i = 2 * i + (1 if row[feature] <= threshold else 2)
        return self.leaves[i - len(self.nodes)]


def to_table(model, depth: int) -> Table:
    t = model.tree_
    nodes = [(0, ALWAYS)] * (2 ** depth - 1)
    leaves = [NONE] * 2 ** depth

    def fill(node: int, place: int, level: int) -> None:
        if level == depth:
            leaves[place - len(nodes)] = str(model.classes_[np.argmax(t.value[node])])
        elif t.children_left[node] == -1:          # dal erken bitti: hep sola git, yaprağı koru
            fill(node, 2 * place + 1, level + 1)
        else:
            nodes[place] = (int(t.feature[node]), math.floor(t.threshold[node]))
            fill(t.children_left[node], 2 * place + 1, level + 1)
            fill(t.children_right[node], 2 * place + 2, level + 1)

    fill(0, 0, 0)

    # İki tarafı da aynı kararı veren düğüm gereksizdir; aşağıdan yukarı doldurma düğümüne çevrilir.
    def collapse(place: int) -> str | None:
        """Alt ağacın tek kararı; birden fazla karar varsa None."""
        if place >= len(nodes):
            return leaves[place - len(nodes)]
        left, right = collapse(2 * place + 1), collapse(2 * place + 2)
        if nodes[place][1] == ALWAYS:
            return left
        if left is not None and left == right:
            nodes[place] = (0, ALWAYS)
            return left
        return None

    collapse(0)
    return Table(depth, tuple(nodes), tuple(leaves))


def to_header(tables: dict[int, Table], algorithm_ids: dict[str, int]) -> str:
    """firmware/selector/tree_data.h içeriği. Yaprak: algoritma numarası x 32 + B; 0 = seçenek yok."""
    def leaf(text):
        choice = parse(text)
        return 32 * algorithm_ids[choice[0]] + choice[1] if choice else 0

    lines = ["/* scripts/train_tree.py üretti; elle değiştirmeyin. */",
             f"#define TREE_DEPTH {next(iter(tables.values())).depth}",
             f"/* girdiler: {', '.join(f'{i}={n}' for i, n in enumerate(FEATURES))} */"]
    for floor, table in tables.items():
        lines += [f"static const uint8_t tree{floor}_feature[] = "
                  f"{{{', '.join(str(f) for f, _ in table.nodes)}}};",
                  f"static const uint16_t tree{floor}_threshold[] = "
                  f"{{{', '.join(str(t) for _, t in table.nodes)}}};",
                  f"static const uint8_t tree{floor}_leaf[] = "
                  f"{{{', '.join(str(leaf(x)) for x in table.leaves)}}};"]
    return "\n".join(lines) + "\n"
