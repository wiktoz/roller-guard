#include "rg_radio.h"

#include <string.h>
#include "main.h"
#include "board.h"              /* biblioteka rfm95: BoardInitMcu(), Radio */
#include "sx1276Regs-Fsk.h"     /* REG_LNA, flagi RegIrqFlags1 */
#include "radio_params.h"       /* common/ */
#include "rg_protocol.h"

#define TX_WAIT_MS          100u        /* ramka 44 B trwa ~9 ms */
#define FSK_SYNC_LEN        3u

/* Limit zajętości kanału: 1 % w podpaśmie 868,0–868,6 MHz (ETSI EN 300 220).
 * Wiadro żetonów: przyrost 10 ms czasu nadawania na każdą sekundę, pojemność 2 s. */
#define DC_REFILL_US_PER_MS 10u
#define DC_BUCKET_MAX_US    2000000u

/* Wykrywanie zagłuszania po stronie węzła */
#define NOISE_SAMPLE_MS     50u
#define JAM_MARGIN_DB       20
#define JAM_HOLD_MS         1000u

/* Wzmocnienie LNA po restarcie odbiornika: G1 (maksymalne) + boost HF, jak w RadioRegsInit biblioteki. */
#define LNA_DEFAULT         (RF_LNA_GAIN_G1 | RF_LNA_BOOST_ON)
#define LNA_GAIN(reg)       ((uint8_t)((reg) >> 5))

static RadioEvents_t events;
static rg_radio_stats_t stats;

/* Bufor odbiorczy: zapis w przerwaniu, odczyt w pętli głównej (jeden producent, jeden konsument). */
static rg_rx_frame_t rx_ring[RG_RADIO_RX_SLOTS];
static volatile uint8_t rx_head, rx_tail;

static volatile bool tx_done, tx_timeout;
static bool rx_suspect;                 /* poprzednia próbka: odbiornik w trakcie ramki albo z obniżonym LNA */
static uint8_t cur_ch = RG_HOP_RENDEZVOUS;

static uint32_t dc_bucket_us = DC_BUCKET_MAX_US;
static uint32_t dc_last_ms;

static int16_t  noise_floor = -120;     /* śledzone minimum tła (z powolnym powrotem w górę) */
static int32_t  noise_avg_x16 = -120 * 16;
static uint32_t noise_last_ms, busy_since_ms;
static bool     busy, noise_init;

/* ------------------------------------------------------------------ blokada przerwań radia */

/* Biblioteka rfm95 wywołuje obsługę zdarzeń w przerwaniach EXTI (DIO0..DIO5) i RTC (timery).
 * Pętla główna nie może jej w tym czasie przerwać w połowie transakcji SPI ani w połowie
 * modyfikacji listy timerów. Blokujemy tylko te linie, SysTick (HAL_GetTick) działa dalej. */
static const IRQn_Type radio_irqs[] = {
    EXTI1_IRQn, EXTI2_IRQn, EXTI8_IRQn, EXTI13_IRQn, EXTI14_IRQn, EXTI15_IRQn, RTC_IRQn,
};

static void radio_lock(void)
{
    for (unsigned i = 0; i < sizeof(radio_irqs) / sizeof(radio_irqs[0]); i++) {
        HAL_NVIC_DisableIRQ(radio_irqs[i]);
    }
    __DSB();
    __ISB();
}

static void radio_unlock(void)
{
    for (unsigned i = 0; i < sizeof(radio_irqs) / sizeof(radio_irqs[0]); i++) {
        HAL_NVIC_EnableIRQ(radio_irqs[i]);
    }
}

/* ------------------------------------------------------------------ przerwania (kontekst ISR) */

/* Restart odbiornika z przywróceniem pełnego wzmocnienia LNA (wołać pod radio_lock()).
 *
 * Automatyczne AGC SX1276 (tryb FSK) ustawia wzmocnienie LNA przy wykryciu preambuły i NIE wraca do G1
 * ani przy restarcie bitem RestartRx, ani przy przejściu w standby. Po jednej silnej ramce (płytki obok
 * siebie albo nadajnik atakującego przy antenie) odbiornik zostawał na G6, czyli o ~48 dB mniej czuły,
 * aż do następnego zapisu RegLna. Wynik: zawyżone tło (-65 zamiast -100 dBm) i "głuchy" odbiornik.
 * Potwierdzone pomiarem na bramce (RegLna 0xC3 po ramce, 0x23 po zapisie). */
static void rx_restart_locked(void)
{
    Radio.Standby();
    Radio.Write(REG_LNA, LNA_DEFAULT);
    Radio.Rx(0);
}

static void on_rx_done(uint8_t *payload, uint16_t size, int16_t rssi, int8_t snr)
{
    (void)snr;
    stats.rx_ok++;
    if (size != RG_FRAME_LEN) {
        return;                         /* nie nasza ramka: filtr przed jakąkolwiek dalszą pracą */
    }
    uint8_t next = (uint8_t)((rx_head + 1) % RG_RADIO_RX_SLOTS);
    if (next == rx_tail) {
        stats.rx_overflow++;
        return;
    }
    rg_rx_frame_t *f = &rx_ring[rx_head];
    memcpy(f->data, payload, size);
    f->len = (uint8_t)size;
    f->rssi = rssi;
    f->t_ms = HAL_GetTick();
    rx_head = next;
}

static void on_rx_error(void)   { stats.rx_crc_err++; }
static void on_tx_done(void)    { tx_done = true; }
static void on_tx_timeout(void) { tx_timeout = true; }

/* ------------------------------------------------------------------ API */

int rg_radio_init(void)
{
    BoardInitMcu();                     /* RTC + SPI1 + piny radia */

    events.TxDone = on_tx_done;
    events.TxTimeout = on_tx_timeout;
    events.RxDone = on_rx_done;
    events.RxError = on_rx_error;
    Radio.Init(&events);

    /* Poprawka wyścigu w rfm95-lib (patrz apps/lab_radio_tx.c): RTC z tym samym priorytetem co DIO. */
    HAL_NVIC_SetPriority(RTC_IRQn, 1, 0);

    Radio.SetChannel(rg_radio_channel_hz(RG_HOP_RENDEZVOUS));
    cur_ch = RG_HOP_RENDEZVOUS;
    Radio.SetTxConfig(MODEM_FSK, TX_OUTPUT_POWER, FSK_FDEV, 0, FSK_DATARATE, 0,
                      FSK_PREAMBLE_LENGTH, FSK_FIX_LENGTH_PAYLOAD_ON, FSK_CRC_ON, 0, 0, false, 3000);
    Radio.SetRxConfig(MODEM_FSK, FSK_BANDWIDTH, FSK_DATARATE, 0, FSK_AFC_BANDWIDTH,
                      FSK_PREAMBLE_LENGTH, 0, FSK_FIX_LENGTH_PAYLOAD_ON, 0, FSK_CRC_ON,
                      false, 0, false, true /* odbiór ciągły */);
    /* W trybie zmiennej długości to maksimum: radio samo odrzuca dłuższe ramki. */
    Radio.SetMaxPayloadLength(MODEM_FSK, RG_FRAME_LEN);

    dc_last_ms = HAL_GetTick();
    radio_lock();
    Radio.Rx(0);
    radio_unlock();
    return 0;
}

bool rg_radio_receive(rg_rx_frame_t *f)
{
    if (rx_tail == rx_head) {
        return false;
    }
    *f = rx_ring[rx_tail];
    __DMB();
    rx_tail = (uint8_t)((rx_tail + 1) % RG_RADIO_RX_SLOTS);

    /* Pełny restart po każdej ramce: biblioteka restartuje tylko bitem RestartRxWithoutPllLock,
     * co nie przywraca wzmocnienia LNA (patrz rx_restart_locked()). */
    radio_lock();
    rx_restart_locked();
    radio_unlock();
    return true;
}

uint32_t rg_radio_airtime_us(uint8_t len)
{
    uint32_t bytes = FSK_PREAMBLE_LENGTH + FSK_SYNC_LEN + 1u + len + (FSK_CRC_ON ? 2u : 0u);
    return bytes * 8u * 1000000u / FSK_DATARATE;
}

static void dc_refill(uint32_t now)
{
    uint32_t add = (now - dc_last_ms) * DC_REFILL_US_PER_MS;
    dc_last_ms = now;
    dc_bucket_us = (dc_bucket_us + add > DC_BUCKET_MAX_US) ? DC_BUCKET_MAX_US : dc_bucket_us + add;
}

uint32_t rg_radio_channel_hz(uint8_t k)
{
    return (uint32_t)((int32_t)RF_FREQUENCY + ((int32_t)k - RG_HOP_RENDEZVOUS) * (int32_t)RF_CHANNEL_SPACING);
}

uint8_t rg_radio_channel(void)
{
    return cur_ch;
}

void rg_radio_tune(uint8_t k)
{
    if (k == cur_ch || k >= RG_HOP_CHANNELS) {
        return;
    }
    radio_lock();
    Radio.Standby();
    Radio.SetChannel(rg_radio_channel_hz(k));
    Radio.Write(REG_LNA, LNA_DEFAULT);
    Radio.Rx(0);
    radio_unlock();
    cur_ch = k;
    rx_suspect = false;
}

bool rg_radio_send(const uint8_t *frame, uint8_t len)
{
    return rg_radio_send_on(cur_ch, frame, len);
}

bool rg_radio_send_on(uint8_t k, const uint8_t *frame, uint8_t len)
{
    uint32_t air = rg_radio_airtime_us(len);
    uint32_t t0 = HAL_GetTick();

    dc_refill(t0);
    if (dc_bucket_us < air) {
        stats.tx_blocked++;
        return false;
    }
    dc_bucket_us -= air;

    uint8_t buf[RG_FRAME_LEN];
    if (len > sizeof(buf)) {
        return false;
    }
    memcpy(buf, frame, len);            /* biblioteka chce wskaźnika bez const */

    tx_done = tx_timeout = false;
    radio_lock();
    Radio.Sleep();                      /* czyści FIFO i przerywa ewentualny odbiór */
    if (k != cur_ch && k < RG_HOP_CHANNELS) {
        Radio.SetChannel(rg_radio_channel_hz(k));
        cur_ch = k;
    }
    Radio.Send(buf, len);
    radio_unlock();

    while (!tx_done && !tx_timeout && HAL_GetTick() - t0 < TX_WAIT_MS) {
    }

    /* Po nadaniu tylko Rx(0), bez rx_restart_locked(): sekwencja TX -> Standby -> RX w tej bibliotece
     * gubiła odpowiedź bramki przychodzącą ~40 ms później (6/6 JOIN_ACK utraconych w teście, POLL-e
     * w innych chwilach dochodziły). LNA nie wymaga tu resetu: każdą odebraną ramkę kończy
     * rx_restart_locked() w rg_radio_receive(), a strażnik w rg_radio_poll_noise() łapie resztę. */
    radio_lock();
    Radio.Rx(0);                        /* z powrotem do odbioru ciągłego */
    radio_unlock();

    if (tx_done) {
        stats.tx_ok++;
        stats.airtime_ms += (air + 500u) / 1000u;
        return true;
    }
    stats.tx_timeout++;
    return false;
}

int16_t rg_radio_rssi(void)
{
    radio_lock();
    int16_t r = Radio.Rssi(MODEM_FSK);
    radio_unlock();
    return r;
}

bool rg_radio_poll_noise(uint32_t now_ms)
{
    if (now_ms - noise_last_ms < NOISE_SAMPLE_MS) {
        return busy && now_ms - busy_since_ms > JAM_HOLD_MS;
    }
    noise_last_ms = now_ms;

    int16_t r = rg_radio_rssi();

    /* Strażnik odbiornika. Ramka trwa ~9 ms, a próbki są co 50 ms: jeśli dwie kolejne próbki widzą
     * odbiór w toku (preambuła / słowo synchronizacji) albo obniżone LNA, odbiornik utknął - np. po
     * ramce odrzuconej przez bibliotekę (zła długość, błąd CRC) albo po samej preambule bez ramki.
     * Próbka i tak trafia do detektora: przy prawdziwym zagłuszaniu RSSI pozostaje wysokie także po
     * restarcie, a fałszywy odczyt z utkniętego LNA trwa najwyżej ~100 ms (alarm wymaga 1 s). */
    radio_lock();
    uint8_t lna = Radio.Read(REG_LNA);
    uint8_t irq1 = Radio.Read(REG_IRQFLAGS1);
    radio_unlock();
    bool suspect = LNA_GAIN(lna) != LNA_GAIN(LNA_DEFAULT) ||
                   (irq1 & (RF_IRQFLAGS1_PREAMBLEDETECT | RF_IRQFLAGS1_SYNCADDRESSMATCH)) != 0;
    if (suspect && rx_suspect) {
        radio_lock();
        rx_restart_locked();
        radio_unlock();
        stats.rx_restarts++;
        suspect = false;
    }
    rx_suspect = suspect;

    /* Tło: średnia krocząca próbek, które nie są wyraźnie ponad tłem (nie wliczamy ramek ani zagłuszania). */
    if (!noise_init) {                  /* pierwsza próbka ustawia punkt startowy */
        noise_init = true;
        noise_avg_x16 = r * 16;
    }
    int16_t avg = (int16_t)(noise_avg_x16 / 16);
    if (r < avg + JAM_MARGIN_DB / 2) {
        noise_avg_x16 += r - avg;
    } else {
        noise_avg_x16 += 1;             /* bardzo powolny powrót w górę, gdyby tło trwale wzrosło */
    }
    noise_floor = (int16_t)(noise_avg_x16 / 16);

    bool now_busy = r > noise_floor + JAM_MARGIN_DB;
    if (now_busy && !busy) {
        busy_since_ms = now_ms;
    }
    busy = now_busy;
    return busy && now_ms - busy_since_ms > JAM_HOLD_MS;
}

int8_t rg_radio_noise_floor(void)
{
    return (int8_t)(noise_floor < -128 ? -128 : noise_floor > 127 ? 127 : noise_floor);
}

const rg_radio_stats_t *rg_radio_stats(void)
{
    return &stats;
}
