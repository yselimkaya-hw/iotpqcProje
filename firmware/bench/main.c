/* Stack ölçümü (stack painting).
 *
 * İşlemden önce stack'in altındaki boş alan bilinen bir değerle boyanır. İşlem bittikten sonra
 * en alttan başlanıp boyanın bozulduğu ilk yere kadar bakılır: stack en fazla oraya inmiştir.
 *
 * ROLE_SIGN / ROLE_VERIFY ile derlenince yalnızca o rolün kodu bağlanır; bunlar ÇALIŞTIRILMAZ,
 * linker map'ten flash ve statik RAM okumak içindir.
 */
#include "api.h"
#include "start.h"

#define READING_BYTES 32
#define MAX_MESSAGE (20 * READING_BYTES)   /* en büyük batch */
#define PAINTED 0x40000u                   /* 256 KB; en büyük kullanımdan fazla olmalı */
#define PATTERN 0xDEADBEEFu
#define KEYS 10
#define MESSAGES 5                         /* anahtar başına */

static uint8_t pk[CRYPTO_PUBLICKEYBYTES], sk[CRYPTO_SECRETKEYBYTES];
static uint8_t message[MAX_MESSAGE], sm[MAX_MESSAGE + CRYPTO_BYTES], opened[MAX_MESSAGE + CRYPTO_BYTES];
static size_t message_length, sm_length, opened_length;
static volatile int result;

#if !defined(ROLE_VERIFY)
static void do_sign(void) { result = crypto_sign(sm, &sm_length, message, message_length, sk); }
#endif
#if !defined(ROLE_SIGN)
static void do_verify(void) { result = crypto_sign_open(opened, &opened_length, sm, sm_length, pk); }
#endif

#if defined(ROLE_SIGN)
int main(void) { do_sign(); return result == 0; }
#elif defined(ROLE_VERIFY)
int main(void) { do_verify(); return result == 0; }
#else

static void do_keypair(void) { result = crypto_sign_keypair(pk, sk); }

/* İşlemin kullandığı stack (byte). Kesme kapalı olduğu için sp'nin altı bize aittir. */
static __attribute__((noinline)) uint32_t stack_used(void (*operation)(void))
{
    uint32_t sp;
    __asm__ volatile("mov %0, sp" : "=r"(sp));
    volatile uint32_t *const bottom = (uint32_t *)(sp - PAINTED);
    for (volatile uint32_t *p = bottom; p < (uint32_t *)sp; p++)
        *p = PATTERN;
    operation();
    volatile uint32_t *p = bottom;
    while (*p == PATTERN)
        p++;
    if (p == bottom) {
        print("HATA boyanan alan yetmedi\n");
        quit(0);
    }
    return sp - (uint32_t)p;
}

static void keep_max(uint32_t *max, uint32_t value) { if (value > *max) *max = value; }

static void report(const char *name, uint32_t value)
{
    print(name);
    print(" ");
    print_number(value);
    print("\n");
}

int main(void)
{
    static const uint8_t batches[MESSAGES] = {1, 2, 5, 10, 20};
    uint32_t keypair = 0, sign = 0, verify = 0, reject = 0, verified = 0, rejected = 0;

    for (int k = 0; k < KEYS; k++) {
        keep_max(&keypair, stack_used(do_keypair));
        for (int i = 0; i < MESSAGES; i++) {
            message_length = batches[i] * READING_BYTES;
            PQCLEAN_randombytes(message, message_length);
            keep_max(&sign, stack_used(do_sign));
            if (result)
                break;
            if (k == 0 && i == 0) {   /* measure.py bunu liboqs ile de doğrular */
                print("pk ");
                print_hex(pk, sizeof pk);
                print("\nsm ");
                print_hex(sm, sm_length);
                print("\n");
            }
            keep_max(&verify, stack_used(do_verify));
            verified += result == 0 && opened_length == message_length;
            /* Bir biti bozulan mesaj reddedilmeli */
            uint32_t position;
            PQCLEAN_randombytes((uint8_t *)&position, sizeof position);
            sm[position % message_length] ^= 1;
            keep_max(&reject, stack_used(do_verify));
            rejected += result != 0;
        }
    }
    report("keypair_stack", keypair);
    report("sign_stack", sign);
    report("verify_stack", verify);
    report("reject_stack", reject);
    report("signatures", KEYS * MESSAGES);
    report("verified", verified);
    report("rejected", rejected);
    report("public_key_bytes", CRYPTO_PUBLICKEYBYTES);
    report("secret_key_bytes", CRYPTO_SECRETKEYBYTES);
    report("signature_bytes", CRYPTO_BYTES);
    return verified == KEYS * MESSAGES && rejected == KEYS * MESSAGES;
}
#endif
