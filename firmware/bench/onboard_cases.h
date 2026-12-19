/* scripts/onboard_model.py üretti; elle değiştirmeyin. */
#include "model.h"
#define CALIBRATION_ITERATIONS 1000000u
static const struct { const char *name; model_condition condition; } CASES[] = {
    {"tipik", {0.01f, 50.0f, 98, 1000.0f, 10000.0f, 64, 1}},
    {"secenek_yok", {0.1f, 50.0f, 98, 1000.0f, 10000.0f, 64, 2}},
    {"en_kotu", {0.01f, 10.0f, 50, 100.0f, 2000.0f, 128, 2}},
};
/* son satır: Monte Carlo yok, yalnızca analitik kısım ve sıralama */
static const model_samples SAMPLES[] = {{20, 5000}, {4, 2500}, {2, 1000}, {0, 0}};
