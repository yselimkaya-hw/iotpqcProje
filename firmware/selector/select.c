#include "select.h"
#include "tree_data.h"

static const struct {
    const uint8_t *feature;
    const uint16_t *threshold;
    const uint8_t *leaf;
} trees[] = {
    {tree1_feature, tree1_threshold, tree1_leaf},
    {tree2_feature, tree2_threshold, tree2_leaf},
    {tree3_feature, tree3_threshold, tree3_leaf},
};

uint8_t select_choice(const uint16_t in[IN_COUNT], uint8_t floor)
{
    unsigned i = 0;
    if (floor < 1 || floor > 3)
        return 0;
    /* i. düğümün çocukları 2i+1 (koşul doğru) ve 2i+2 (yanlış) */
    for (int level = 0; level < TREE_DEPTH; level++) {
        unsigned yes = in[trees[floor - 1].feature[i]] <= trees[floor - 1].threshold[i];
        i = 2 * i + (yes ? 1 : 2);
    }
    return trees[floor - 1].leaf[i - ((1u << TREE_DEPTH) - 1)];
}
