/* Karar ağacı seçicisi: ölçülen ağ koşulundan (algoritma, B) çiftini verir. */
#ifndef SELECT_H
#define SELECT_H
#include <stdint.h>

enum { IN_LOSS, IN_DELAY, IN_FRAGMENT, IN_INTERVAL, IN_RAM, IN_COUNT };

/* in: kayıp (%0,01), gecikme (ms), parça (byte), okuma aralığı (ms), RAM (KB).
 * floor: NIST güvenlik tabanı (1-3); derleme/kurulum ayarıdır, ağdan öğrenilmez.
 * Dönen değer: algoritma numarası x 32 + B (src/protocol.py'deki numaralar); 0 = seçenek yok. */
uint8_t select_choice(const uint16_t in[IN_COUNT], uint8_t floor);

#endif
