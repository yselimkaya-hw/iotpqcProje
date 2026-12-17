/* Başlangıç kodu, QEMU ile konuşma (semihosting) ve ölçüm için rastgele sayı üreteci. */
#include "start.h"

extern uint32_t data_start, data_end, data_load, bss_start, bss_end, stack_top;

static uint32_t semihost(uint32_t operation, const void *argument)
{
    register uint32_t r0 __asm__("r0") = operation;
    register const void *r1 __asm__("r1") = argument;
    __asm__ volatile("bkpt 0xAB" : "+r"(r0) : "r"(r1) : "memory", "cc");
    return r0;
}

void print(const char *text) { semihost(0x04, text); }            /* SYS_WRITE0 */

void print_number(uint32_t value)
{
    char text[11], *p = text + 10;
    *p = 0;
    do
        *--p = (char)('0' + value % 10);
    while (value /= 10);
    print(p);
}

void print_hex(const uint8_t *bytes, size_t n)
{
    char text[3] = {0};
    for (; n--; bytes++) {
        text[0] = "0123456789abcdef"[*bytes >> 4];
        text[1] = "0123456789abcdef"[*bytes & 15];
        print(text);
    }
}

void quit(int ok)
{
    /* SYS_EXIT: ADP_Stopped_ApplicationExit ya da ADP_Stopped_RunTimeErrorUnknown */
    semihost(0x18, (const void *)(ok ? 0x20026u : 0x20023u));
    for (;;)
        ;
}

static void fault_handler(void)
{
    print("HATA fault\n");
    quit(0);
}

/* xorshift32. GÜVENLİ DEĞİLDİR: yalnızca bellek ölçümünü tekrarlanabilir yapmak içindir.
 * Gerçek cihazda donanım rastgele sayı üreteci kullanılmalıdır. Ad, pqm4'ün beklediği addır. */
int PQCLEAN_randombytes(uint8_t *out, size_t n)
{
    static uint32_t state = 20261218;
    while (n--) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        *out++ = (uint8_t)state;
    }
    return 0;
}

/* FN-DSA bunu yalnızca tohum verilmezse çağırır; pqm4'ün api.c'si hep tohum verir. Yanlışlıkla
 * çağrılırsa işlem başarısız olsun diye 0 (hata) döner. */
int fndsa_sysrng(void *out, size_t n) { (void)out; (void)n; return 0; }

int main(void);

void reset_handler(void)
{
    for (uint32_t *to = &data_start, *from = &data_load; to < &data_end;)
        *to++ = *from++;
    for (uint32_t *p = &bss_start; p < &bss_end;)
        *p++ = 0;
    *(volatile uint32_t *)0xE000ED88 |= 0xFu << 20;   /* CPACR: FPU'yu aç */
    __asm__ volatile("dsb\n isb");
    quit(main());
}

__attribute__((section(".vectors"), used)) static const void *const vectors[16] = {
    &stack_top, (void *)reset_handler,
    (void *)fault_handler, (void *)fault_handler, (void *)fault_handler,
    (void *)fault_handler, (void *)fault_handler,
};
