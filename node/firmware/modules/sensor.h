#ifndef SENSOR_H
#define SENSOR_H

/*
 * Wejścia czujnika na shieldzie PW, odpytywane co SENSOR_POLL_MS z eliminacją drgań styków.
 * Odpytywanie zamiast przerwań: linie EXTI przycisków B1 (PC8) i B2 (PA2) są zajęte przez
 * DIO5 (PB8) i DIO0 (PB2) radia, a na STM32U5 jedna linia EXTI obsługuje jeden port.
 *
 *   B1 (PC8)  impuls z linki rolety (w prototypie: naciśnięcie = jeden impuls)
 *   B2 (PA2)  styk sabotażowy obudowy (w prototypie: naciśnięcie przełącza otwarta/zamknięta)
 *   B3 (PA3)  diagnostyka: wypisanie stanu na konsolę
 */

#include <stdbool.h>
#include <stdint.h>

#define SENSOR_POLL_MS      5u
#define SENSOR_DEBOUNCE_MS  20u

typedef enum {
    SENSOR_B1 = 0,
    SENSOR_B2,
    SENSOR_B3,
    SENSOR_COUNT
} sensor_input_t;

typedef struct {
    uint8_t  pressed;           /* maska bitów (1 << sensor_input_t): naciśnięcia od ostatniego wywołania */
    uint32_t t_press_ms[SENSOR_COUNT];  /* chwila pierwszej zmiany stanu (przed eliminacją drgań) */
} sensor_events_t;

/* Odczytuje poziom spoczynkowy wejść (przyciski nienaciśnięte przy starcie). */
void sensor_init(void);

/* Wywoływać często z pętli głównej; sama pilnuje odstępu SENSOR_POLL_MS. */
void sensor_poll(uint32_t now_ms, sensor_events_t *ev);

#endif /* SENSOR_H */
