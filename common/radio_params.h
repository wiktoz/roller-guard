#ifndef RADIO_PARAMS_H
#define RADIO_PARAMS_H

/* Wspólne parametry radia: czujnik (Nucleo) i centrala (RPi) */

#define RF_FREQUENCY                868300000   /* Hz, środek podpasma 868,0–868,6 MHz */
#define RF_CHANNEL_SPACING          100000      /* Hz, kanały sąsiednie (etap 3, zad. 3–4) */
#define TX_OUTPUT_POWER             14          /* dBm, 25 mW – limit dla tego podpasma */

#define FSK_FDEV                    25000       /* Hz, dewiacja */
#define FSK_DATARATE                50000       /* bps */
#define FSK_BANDWIDTH               50000       /* Hz, szerokość pasma odbiornika (single side) */
#define FSK_AFC_BANDWIDTH           83333       /* Hz */
#define FSK_PREAMBLE_LENGTH         5           /* bajty, takie same dla TX i RX */
#define FSK_FIX_LENGTH_PAYLOAD_ON   0           /* 0 = ramka o zmiennej długości */
#define FSK_CRC_ON                  1           /* CRC sprawdzane sprzętowo */

/* Ramka pomiarowa (etap 3) */
#define MEAS_FRAME_TYPE             0xB3        /* znacznik ramki pomiarowej */
#define MEAS_FRAME_LEN              16          /* bajty */
#define MEAS_TX_INTERVAL_MS         500         /* odstęp między ramkami → aktywność < 1 % */
#define MEAS_SERIES_LEN             100         /* ramek w serii (punkt pomiarowy, 50 s) */
#define MEAS_JAM_FRAME_TYPE         0xB4        /* znacznik ramki zakłócacza (zad. 3–4) */
#define MEAS_JAM_LEN                60          /* bajty; z bajtem długości mieści się w FIFO (64 B) */

#endif /* RADIO_PARAMS_H */