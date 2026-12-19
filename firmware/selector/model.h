/* Analitik model tabanlı seçici, sensörde çalışacak biçimde (araştırma sorusu 3).
 *
 * src/selector.py ile aynı hesabı yapar, ama:
 *   - tek duyarlıklı float kullanır (Cortex-M4F'nin FPU'su yalnızca float yapar),
 *   - exp/log gerekmez: (1-p)^(n+1) tam sayı kuvvetidir, çarpmayla alınır,
 *   - adayları enerjiye göre sıralar ve deadline'ı (tek pahalı adım, Monte Carlo) yalnızca diğer
 *     kısıtları sağlayan en ucuz adaydan başlayarak, ilk uygun adayı bulana kadar hesaplar.
 *     Seçilen aday, hepsini hesaplayıp en ucuzunu almakla aynıdır.
 */
#ifndef MODEL_H
#define MODEL_H
#include <stdint.h>

typedef struct {
    float loss;          /* tek yön kayıp, 0-1 */
    float delay_ms;      /* tek yön gecikme D */
    uint16_t fragment;   /* f, byte */
    float interval_ms;   /* okuma aralığı T_s */
    float deadline_ms;
    uint16_t ram_kb;
    uint8_t floor;       /* NIST güvenlik tabanı; kurulum ayarıdır, ağdan öğrenilmez */
} model_condition;

/* Monte Carlo ayarı: runs bağımsız koşu x messages mesaj (Python'da 20 x 5000). */
typedef struct {
    uint16_t runs;
    uint16_t messages;
} model_samples;

/* Sayaçlar: "kaç işlem" sorusunun cevabı. */
typedef struct {
    uint32_t evaluated;  /* analitik olarak değerlendirilen aday */
    uint32_t mc_runs;    /* deadline için Monte Carlo yapılan aday */
    uint32_t samples;    /* çekilen servis süresi örneği */
} model_counters;

/* Dönen değer: seçilen adayın model_data.h'deki sırası; -1 = uygun seçenek yok.
 * energy_uj: seçilenin okuma başına enerjisi (NULL olabilir). */
int model_select(const model_condition *c, model_samples s, model_counters *count,
                 float *energy_uj);

#endif
