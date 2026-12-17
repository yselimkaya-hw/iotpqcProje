/* scripts/train_tree.py üretti; elle değiştirmeyin. */
#define TREE_DEPTH 4
/* girdiler: 0=loss_centi_pct, 1=delay_ms, 2=fragment_bytes, 3=interval_ms, 4=ram_kb */
static const uint8_t tree1_feature[] = {0, 3, 3, 3, 0, 0, 0, 0, 0, 0, 2, 3, 0, 4, 1};
static const uint16_t tree1_threshold[] = {257, 35000, 35000, 5500, 199, 840, 733, 105, 65535, 65535, 73, 550, 65535, 40, 159};
static const uint8_t tree1_leaf[] = {74, 202, 69, 69, 74, 74, 202, 74, 202, 197, 194, 194, 74, 202, 197, 194};
static const uint8_t tree2_feature[] = {0, 3, 0, 0, 3, 2, 0, 0, 1, 0, 0, 0, 3, 2, 0};
static const uint16_t tree2_threshold[] = {257, 550, 328, 42, 35000, 74, 342, 65535, 26, 65535, 232, 65535, 550, 86, 65535};
static const uint8_t tree2_leaf[] = {74, 74, 74, 0, 69, 69, 74, 0, 0, 0, 0, 69, 0, 66, 0, 0};
static const uint8_t tree3_feature[] = {3, 0, 0, 3, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
static const uint16_t tree3_threshold[] = {35000, 22, 65535, 5500, 33, 65535, 65535, 65535, 65535, 143, 245, 65535, 65535, 65535, 65535};
static const uint8_t tree3_leaf[] = {106, 106, 101, 0, 106, 101, 101, 98, 106, 0, 106, 106, 106, 0, 0, 0};
