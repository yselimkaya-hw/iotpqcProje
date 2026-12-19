/* src/onboard.py üretti (scripts/onboard_model.py); elle değiştirmeyin. */
#include <stdint.h>
#define READING_BYTES 32u
#define MAX_ATTEMPTS 10
#define RATE_KBIT 250.0f
#define TIMEOUT_MARGIN_MS 50.0f
#define HEADER_BYTES 13u
#define ACK_BYTES 6u
#define LOWER_HEADER_BYTES 42u   /* Ethernet+IP+UDP (emülasyon) */
#define PHY_BYTES 6u
#define MAC_BYTES 11u
#define FRAG_FIRST_BYTES 4u
#define FRAG_NEXT_BYTES 5u
#define ACK_AIR_BYTES 23u
#define TX_BYTE_UJ 1.83744f
#define RX_BYTE_UJ 1.98528f
#define MIN_SUCCESS 0.99f
#define MIN_ON_TIME 0.99f
typedef struct {
    uint8_t algorithm_id, nist_category;
    uint16_t signature_bytes, signature_max_bytes;
    uint32_t sign_stack_bytes;
    float sign_ms, verify_ms, sign_uj;
} implementation;
static const implementation IMPLEMENTATIONS[] = {
    {6, 1, 666, 666, 41952, 133.748125f, 0.32f, 17654.752500000002f},  /* Falcon-padded-512 (m4f) */
    {2, 2, 2420, 2420, 44816, 23.470958333333332f, 0.25f, 3098.1665000000003f},  /* ML-DSA-44 (m4f) */
    {2, 2, 2420, 2420, 5020, 53.14260119047619f, 0.25f, 7014.823357142857f},  /* ML-DSA-44 (m4fstack) */
    {3, 3, 3309, 3309, 68872, 36.864113095238096f, 0.31f, 4866.0629285714285f},  /* ML-DSA-65 (m4f) */
    {3, 3, 3309, 3309, 6556, 102.63501785714286f, 0.31f, 13547.822357142857f},  /* ML-DSA-65 (m4fstack) */
    {4, 1, 7856, 7856, 2556, 45580.70338095238f, 1.89f, 6016652.846285715f},  /* SLH-DSA-SHA2-128s (clean) */
};
static const uint8_t BATCHES[] = {1, 2, 5, 10, 20};
#define BATCH_COUNT (sizeof BATCHES / sizeof BATCHES[0])
#define CANDIDATE_COUNT (sizeof IMPLEMENTATIONS / sizeof IMPLEMENTATIONS[0] * BATCH_COUNT)
