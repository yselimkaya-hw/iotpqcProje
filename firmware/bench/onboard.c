/* Analitik seçicinin (firmware/selector/model.c) Cortex-M4'te kaç komut tuttuğunu ölçer.
 *
 * QEMU zamanı ölçmez, ama "-icount shift=0" ile sanal saat her komutta 1 ns ilerler. CMSDK
 * zamanlayıcısının (25 MHz) saydığı tick'ler bu yüzden komut sayısıyla orantılıdır. Oran, komut
 * sayısı bilinen bir döngüyle ölçülür (calibrate). Komut sayısı cycle değildir: dönüşüm
 * scripts/onboard_model.py'de bir CPI aralığıyla yapılır.
 *
 * Çıktı (satır başına): DURUM <ad> <örnek> <seçim> <tick> <analitik aday> <MC aday> <örnek sayısı>
 */
#include "start.h"
#include "model.h"
#include "onboard_cases.h"

#define TIMER_CTRL (*(volatile uint32_t *)0x40000000u)
#define TIMER_VALUE (*(volatile uint32_t *)0x40000004u)
#define TIMER_RELOAD (*(volatile uint32_t *)0x40000008u)

static uint32_t now(void) { return TIMER_VALUE; }   /* aşağı sayar */

/* 2 komutluk döngü (subs + bne), iterations kez. */
static uint32_t calibrate(uint32_t iterations)
{
    uint32_t start = now();
    __asm__ volatile("1: subs %0, %0, #1\n bne 1b" : "+r"(iterations) : : "cc");
    return start - now();
}

int main(void)
{
    TIMER_RELOAD = 0xFFFFFFFFu;
    TIMER_VALUE = 0xFFFFFFFFu;
    TIMER_CTRL = 1;

    print("KALIBRASYON ");
    print_number(CALIBRATION_ITERATIONS * 2);
    print(" ");
    print_number(calibrate(CALIBRATION_ITERATIONS));
    print("\n");

    for (unsigned i = 0; i < sizeof CASES / sizeof CASES[0]; i++) {
        for (unsigned j = 0; j < sizeof SAMPLES / sizeof SAMPLES[0]; j++) {
            model_counters count = {0, 0, 0};
            uint32_t start = now();
            int choice = model_select(&CASES[i].condition, SAMPLES[j], &count, 0);
            uint32_t ticks = start - now();
            print("DURUM ");
            print(CASES[i].name);
            print(" ");
            print_number(j);
            print(" ");
            print_number((uint32_t)(choice + 1));   /* 0 = seçenek yok */
            print(" ");
            print_number(ticks);
            print(" ");
            print_number(count.evaluated);
            print(" ");
            print_number(count.mc_runs);
            print(" ");
            print_number(count.samples);
            print("\n");
        }
    }
    return 1;
}
