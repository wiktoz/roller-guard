/*
 * lab_meas: nadajnik do badania łącza radiowego (etap 3).
 *
 *   B1  seria: MEAS_SERIES_LEN ramek co MEAS_TX_INTERVAL_MS na kanale 0 (numer serii od 1 po resecie)
 *   B2  zakłócacz włącz/wyłącz: ramki MEAS_JAM_LEN B jedna za drugą na kanale sąsiednim
 *   B3  kanał zakłócacza: +1 -> +2 -> -1 -> -2
 *
 *   LED1  seria trwa / zakłócacz na kanale dodatnim
 *   LED2  nadana ramka
 *   LED3  zakłócacz: 1 albo 2 błyski co 1,5 s = odstęp 1 albo 2 kanały
 *
 * Zakłócacz nadaje ciągle i łamie limit 1 % czasu nadawania: włączać tylko na czas pomiaru.
 */
#include <string.h>

#include "main.h"
#include "app.h"
#include "board.h"
#include "radio_params.h"
#include "console.h"
#include "sensor.h"

static RadioEvents_t events;
static volatile bool tx_done;

/* Po wysłaniu ramki radio FSK zostaje w nadawaniu i emituje nośną, więc od razu przechodzi w standby. */
static void on_tx_done(void)    { Radio.Standby(); tx_done = true; }
static void on_tx_timeout(void) { Radio.Sleep(); tx_done = true; }

/* -DJAM_CHANNEL=k ustala kanał zakłócacza przy kompilacji (B3 nic wtedy nie zmienia). */
#ifdef JAM_CHANNEL
static const int8_t jam_channels[] = { JAM_CHANNEL };
#else
static const int8_t jam_channels[] = { +1, +2, -1, -2 };
#endif

static void set_channel(int8_t k)
{
    Radio.Sleep();
    Radio.SetChannel((uint32_t)((int32_t)RF_FREQUENCY + k * (int32_t)RF_CHANNEL_SPACING));
}

/* Ramka pomiarowa: typ, seq (BE), moc, kanał, numer serii, wypełnienie. */
static void build_meas(uint8_t *b, uint16_t seq, uint8_t series)
{
    static const char pad[] = "BIRC-STAGE3";
    memset(b, 0, MEAS_FRAME_LEN);
    b[0] = MEAS_FRAME_TYPE;
    b[1] = (uint8_t)(seq >> 8);
    b[2] = (uint8_t)seq;
    b[3] = (uint8_t)(int8_t)TX_OUTPUT_POWER;
    b[4] = 0;
    b[5] = series;
    size_t n = MEAS_FRAME_LEN - 6;
    memcpy(&b[6], pad, n < sizeof(pad) - 1 ? n : sizeof(pad) - 1);
}

static void led(GPIO_TypeDef *port, uint16_t pin, bool on)
{
    HAL_GPIO_WritePin(port, pin, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void app_main(void)
{
    BoardInitMcu();
    console_init();
    sensor_init();

    events.TxDone    = on_tx_done;
    events.TxTimeout = on_tx_timeout;
    Radio.Init(&events);
    HAL_NVIC_SetPriority(RTC_IRQn, 1, 0);   // jak w lab_radio_tx
    Radio.SetTxConfig(MODEM_FSK, TX_OUTPUT_POWER, FSK_FDEV, 0, FSK_DATARATE, 0,
                      FSK_PREAMBLE_LENGTH, FSK_FIX_LENGTH_PAYLOAD_ON, FSK_CRC_ON,
                      0, 0, false, 3000);
    set_channel(0);
    LOG("lab_meas: B1 seria %u ramek co %u ms, B2 zakłócacz, B3 kanał zakłócacza",
        (unsigned)MEAS_SERIES_LEN, (unsigned)MEAS_TX_INTERVAL_MS);

    uint8_t meas[MEAS_FRAME_LEN];
    uint8_t jam[MEAS_JAM_LEN];
    uint32_t x = HAL_GetTick() * 2654435761u + 1u;   // xorshift32: losowa treść ramki zakłócacza
    for (size_t i = 0; i < sizeof(jam); i++) {
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        jam[i] = (uint8_t)x;
    }
    jam[0] = MEAS_JAM_FRAME_TYPE;

    uint8_t series = 0;
    uint16_t seq = 0;
    bool series_on = false, jam_on = false, busy = false;
    uint32_t next_tx = 0, led2_off = 0, jam_count = 0;
    unsigned jam_idx = 0;
    int8_t tuned = 0;                   // kanał, na który radio jest nastrojone

    while (1) {
        uint32_t now = HAL_GetTick();
        sensor_events_t ev;
        sensor_poll(now, &ev);

        if ((ev.pressed & (1u << SENSOR_B1)) && !series_on && !jam_on) {
            series++;
            seq = 0;
            series_on = true;
            next_tx = now;
            if (tuned != 0) {
                set_channel(0);
                tuned = 0;
            }
            LOG("seria %u: start", series);
        }
        if ((ev.pressed & (1u << SENSOR_B2)) && !series_on) {
            jam_on = !jam_on;
            if (jam_on) {
                jam_count = 0;
                LOG("zakłócacz: start, kanał %+d", jam_channels[jam_idx]);
            } else {
                LOG("zakłócacz: stop po %lu ramkach", (unsigned long)jam_count);
            }
        }
        if ((ev.pressed & (1u << SENSOR_B3)) && !series_on) {
            jam_idx = (jam_idx + 1) % sizeof(jam_channels);
            LOG("kanał zakłócacza: %+d", jam_channels[jam_idx]);
        }

        if (busy && tx_done) {
            busy = false;
            if (jam_on) {
                jam_count++;
            }
        }

        if (series_on && !busy && (int32_t)(now - next_tx) >= 0) {
            build_meas(meas, seq, series);
            tx_done = false;
            busy = true;
            Radio.Send(meas, sizeof(meas));
            led(LED2_GPIO_Port, LED2_Pin, true);
            led2_off = now + 30;
            next_tx += MEAS_TX_INTERVAL_MS;
            if (++seq >= MEAS_SERIES_LEN) {
                series_on = false;
                LOG("seria %u: koniec (%u ramek)", series, (unsigned)MEAS_SERIES_LEN);
            }
        }

        if (jam_on && !busy) {
            if (tuned != jam_channels[jam_idx]) {
                tuned = jam_channels[jam_idx];
                set_channel(tuned);
            }
            tx_done = false;
            busy = true;
            Radio.Send(jam, sizeof(jam));
            led(LED2_GPIO_Port, LED2_Pin, true);
            led2_off = now + 30;
        }

        if (!jam_on && (int32_t)(now - led2_off) >= 0) {
            led(LED2_GPIO_Port, LED2_Pin, false);
        }
        if (jam_on) {
            int8_t k = jam_channels[jam_idx];
            unsigned n = (unsigned)(k < 0 ? -k : k);
            uint32_t ph = now % 1500u;           // n błysków po 150 ms co 1,5 s
            led(LED1_GPIO_Port, LED1_Pin, k > 0);
            led(LED3_GPIO_Port, LED3_Pin, ph < n * 300u && (ph % 300u) < 150u);
        } else {
            led(LED1_GPIO_Port, LED1_Pin, series_on);
            led(LED3_GPIO_Port, LED3_Pin, false);
        }
    }
}
