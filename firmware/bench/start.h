#ifndef START_H
#define START_H
#include <stddef.h>
#include <stdint.h>

void print(const char *text);
void print_number(uint32_t value);
void print_hex(const uint8_t *bytes, size_t n);
void quit(int ok);
int PQCLEAN_randombytes(uint8_t *out, size_t n);

#endif
