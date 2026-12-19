/* Analitik model tabanlı seçici. Açıklama: model.h. Formüller src/model/analytic.py,
 * src/model/queueing.py ve src/selector.py'dekilerin aynısıdır; her satırın karşılığı yorumda. */
#include "model.h"
#include "model_data.h"

#define K MAX_ATTEMPTS

typedef struct {
    float energy;        /* okuma başına µJ */
    float success;       /* 1 - (1-q)^K */
    float rho;           /* E[S] / (B*T_s) */
    float values[K + 1]; /* servis süresi: k başarısız denemeden sonra (k = K: vazgeçildi) */
    float cdf[K];        /* P(servis indeksi <= k), k = 0..K-1 */
    uint8_t ok;          /* deadline dışındaki kısıtlar sağlanıyor mu */
} evaluation;

/* x^e, e >= 0: kare alarak üs (log2(e) kadar çarpma). */
static float power(float x, unsigned e)
{
    float result = 1.0f;
    while (e) {
        if (e & 1)
            result *= x;
        x *= x;
        e >>= 1;
    }
    return result;
}

/* Paketlerin hatta basılma süresi (analytic.transmit_ms): bit / (kbit/s) = ms */
static float transmit_ms(float payload, unsigned packets, unsigned header)
{
    return (payload + packets * (float)(header + LOWER_HEADER_BYTES)) * 8.0f / RATE_KBIT;
}

static void evaluate(const model_condition *c, unsigned index, evaluation *e)
{
    const implementation *impl = &IMPLEMENTATIONS[index / BATCH_COUNT];
    unsigned batch = BATCHES[index % BATCH_COUNT];
    unsigned message = batch * READING_BYTES + impl->signature_bytes;
    unsigned n = (message + c->fragment - 1) / c->fragment;          /* n = ceil(m / f) */
    float q = power(1.0f - c->loss, n + 1);                           /* q = (1-p)^(n+1) */
    float r = 1.0f - q;
    float fail_all = power(r, K);                                     /* (1-q)^K */
    e->success = 1.0f - fail_all;
    float tries = q > 0.0f ? e->success / q : (float)K;               /* E[min(N, K)] */

    /* Enerji (Device.energy_uj): deneme * byte * E_tx + teslimde ACK * E_rx + imzalama */
    unsigned sixlowpan = n > 1 ? FRAG_FIRST_BYTES + (n - 1) * FRAG_NEXT_BYTES : 0;
    unsigned air = message + n * (PHY_BYTES + MAC_BYTES + HEADER_BYTES) + sixlowpan;
    float radio = tries * air * TX_BYTE_UJ + e->success * ACK_AIR_BYTES * RX_BYTE_UJ;
    e->energy = (radio + impl->sign_uj) / batch;

    /* Servis süresi dağılımı (queueing.service) */
    float attempt = transmit_ms(message, n, HEADER_BYTES) + c->delay_ms + impl->verify_ms
                    + transmit_ms(0, 1, ACK_BYTES) + c->delay_ms;
    float tau = n * (float)(c->fragment + HEADER_BYTES + LOWER_HEADER_BYTES) * 8.0f / RATE_KBIT
                + 2.0f * c->delay_ms + TIMEOUT_MARGIN_MS;                 /* Config.wait_ms */
    float mean = 0.0f, rk = 1.0f, cumulative = 0.0f;
    for (unsigned k = 0; k <= K; k++) {
        float p = k < K ? rk * q : rk;                                    /* q(1-q)^k ; (1-q)^K */
        e->values[k] = impl->sign_ms + k * tau + (k < K ? attempt : 0.0f);
        mean += p * e->values[k];
        if (k < K) {
            cumulative += p;
            e->cdf[k] = cumulative;
        }
        rk *= r;
    }
    e->rho = mean / (batch * c->interval_ms);

    /* Deadline dışındaki kısıtlar (Candidate.violations) */
    unsigned ram = impl->sign_stack_bytes + batch * READING_BYTES + impl->signature_max_bytes
                   + HEADER_BYTES + c->fragment;                          /* Device.ram_bytes */
    e->ok = impl->nist_category >= c->floor && ram <= c->ram_kb * 1024u && e->rho < 1.0f
            && e->success >= MIN_SUCCESS;
}

/* Deadline içindeki okuma oranı: Lindley özyinelemesi + Monte Carlo (queueing.on_time_rate).
 * Rastgele sayı üreteci xorshift32; her adayda aynı tohumla başlar (Python'da seed=0). */
static float on_time(const model_condition *c, unsigned index, const evaluation *e,
                     model_samples s, model_counters *count)
{
    unsigned batch = BATCHES[index % BATCH_COUNT];
    if (s.runs == 0 || s.messages == 0)
        return 0.0f;    /* ölçüm için: Monte Carlo yok, yalnızca analitik kısım ve sıralama */
    float period = batch * c->interval_ms, inverse_interval = 1.0f / c->interval_ms;
    uint32_t state = 20261219u, total = 0;
    for (unsigned run = 0; run < s.runs; run++) {
        float wait = 0.0f;                                  /* W_1 = 0 */
        for (unsigned m = 0; m < s.messages; m++) {
            state ^= state << 13;
            state ^= state >> 17;
            state ^= state << 5;
            float u = (state >> 8) * (1.0f / 16777216.0f);  /* [0, 1) */
            unsigned k = 0;
            while (k < K && u >= e->cdf[k])                 /* searchsorted(cdf, u, "right") */
                k++;
            float service = e->values[k];
            if (k < K) {                                    /* teslim edildi */
                /* batch'in en yeni j okuması zamanında: j = floor((deadline - gecikme)/T_s) + 1 */
                float slack = (c->deadline_ms - (wait + service)) * inverse_interval;
                if (slack >= 0.0f) {
                    unsigned j = (unsigned)slack + 1;
                    total += j < batch ? j : batch;
                }
            }
            wait += service - period;                       /* W_{m+1} = max(0, W_m + S_m - B*T_s) */
            if (wait < 0.0f)
                wait = 0.0f;
        }
    }
    count->mc_runs++;
    count->samples += (uint32_t)s.runs * s.messages;
    return (float)total / ((float)s.runs * s.messages * batch);
}

int model_select(const model_condition *c, model_samples s, model_counters *count,
                 float *energy_uj)
{
    static evaluation e[CANDIDATE_COUNT];   /* statik: stack'i büyütmesin */
    uint8_t order[CANDIDATE_COUNT];
    unsigned m = 0;
    for (unsigned i = 0; i < CANDIDATE_COUNT; i++) {
        evaluate(c, i, &e[i]);
        count->evaluated++;
        if (e[i].ok)
            order[m++] = (uint8_t)i;
    }
    /* Uygun olabilecekleri enerjiye göre sırala (araya sokma; eşitlikte önceki sıra korunur). */
    for (unsigned a = 1; a < m; a++) {
        uint8_t x = order[a];
        unsigned b = a;
        for (; b > 0 && e[order[b - 1]].energy > e[x].energy; b--)
            order[b] = order[b - 1];
        order[b] = x;
    }
    for (unsigned a = 0; a < m; a++) {
        if (on_time(c, order[a], &e[order[a]], s, count) >= MIN_ON_TIME) {
            if (energy_uj)
                *energy_uj = e[order[a]].energy;
            return order[a];
        }
    }
    return -1;
}
