#ifndef CONSOLE_H
#define CONSOLE_H

/* Konsola diagnostyczna: printf na wirtualny port szeregowy ST-Link (USART1, 115200 8N1). */

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include "main.h"

void console_init(void);

/* Szesnastkowy zrzut bajtów w jednej linii: "<etykieta>: 0011AABB..." */
void console_hex(const char *label, const uint8_t *data, size_t len);

#define LOG(fmt, ...) printf("[%8lu] " fmt "\r\n", (unsigned long)HAL_GetTick(), ##__VA_ARGS__)

#endif /* CONSOLE_H */
