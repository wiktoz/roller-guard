#ifndef RG_RADIO_H
#define RG_RADIO_H

/*
 * Warstwa radia czujnika nad biblioteką rfm95 (SX1276, FSK, parametry z common/radio_params.h).
 *
 * Model pracy: radio stale słucha (odbiór ciągły). Przerwania DIO radia tylko kopiują poprawne
 * (CRC OK, długość ramki protokołu) ramki do małego bufora; cała kryptografia i logika działa
 * w pętli głównej. Nadawanie jest blokujące (ramka 44 B to ok. 9 ms), po nim radio wraca do odbioru.
 *
 * Wywołania biblioteki z pętli głównej są chronione przed przerwaniami radia (te same rejestry
 * SPI i ta sama lista timerów), patrz radio_lock() w rg_radio.c.
 */

#include <stdbool.h>
#include <stdint.h>
#include "rg_protocol.h"

#define RG_RADIO_RX_SLOTS 4

typedef struct {
    uint8_t  data[RG_FRAME_LEN];
    uint8_t  len;
    int16_t  rssi;              /* [dBm], zmierzone przy synchronizacji */
    uint32_t t_ms;              /* HAL_GetTick() przy odbiorze */
} rg_rx_frame_t;

typedef struct {
    uint32_t rx_ok;             /* ramki z poprawnym CRC radia */
    uint32_t rx_crc_err;        /* ramki z błędnym CRC (szum, kolizja, zakłócenia) */
    uint32_t rx_restarts;       /* restarty odbiornika przez strażnika (utknięte LNA / odbiór) */
    uint32_t rx_overflow;       /* ramki zgubione, bo bufor był pełny */
    uint32_t tx_ok;
    uint32_t tx_timeout;
    uint32_t tx_blocked;        /* nadawanie wstrzymane przez limit czasu zajętości kanału */
    uint32_t airtime_ms;        /* łączny czas nadawania */
} rg_radio_stats_t;

int      rg_radio_init(void);

/* Zdejmuje najstarszą odebraną ramkę. false = bufor pusty. */
bool     rg_radio_receive(rg_rx_frame_t *f);

/* Nadaje na bieżącym kanale i czeka na koniec nadawania. false = limit 1 % wyczerpany albo błąd radia. */
bool     rg_radio_send(const uint8_t *frame, uint8_t len);

/* Kanały 0..RG_HOP_CHANNELS-1: RF_FREQUENCY + (k - RG_HOP_RENDEZVOUS) * RF_CHANNEL_SPACING
 * (868,1..868,5 MHz, docs/02-protokol.md rozdz. 8.5). Po starcie: kanał spotkań. */
/* Nadaje na kanale k i zostaje na nim w odbiorze. */
bool     rg_radio_send_on(uint8_t k, const uint8_t *frame, uint8_t len);
/* Odbiór na kanale k (restart odbiornika tylko przy zmianie kanału). */
void     rg_radio_tune(uint8_t k);
uint8_t  rg_radio_channel(void);
uint32_t rg_radio_channel_hz(uint8_t k);

/* Chwilowe RSSI kanału [dBm]; bez ramki w eterze = poziom tła. */
int16_t  rg_radio_rssi(void);

/* Okresowe próbkowanie tła RF (wywoływać z pętli głównej). Zwraca true, gdy kanał
 * od ponad 1 s jest zajęty sygnałem o RG_JAM_MARGIN_DB powyżej tła (podejrzenie zagłuszania). */
bool     rg_radio_poll_noise(uint32_t now_ms);
int8_t   rg_radio_noise_floor(void);

/* Czas nadawania ramki o danej długości [us] (preambuła + sync + długość + dane + CRC). */
uint32_t rg_radio_airtime_us(uint8_t len);

const rg_radio_stats_t *rg_radio_stats(void);

#endif /* RG_RADIO_H */
