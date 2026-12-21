/* lab_hello: ramka "hello haven" co 1 s na 868,3 MHz, bez szyfrowania (pokaz podsłuchu).
 * Parametry FSK jak w systemie. Wybielanie nie jest szyfrowaniem: URH z
 * gateway/measurements/urh_sx1276.py albo gateway/measurements/sniff.py odczytuje tekst wprost. */
#include "main.h"
#include "app.h"
#include "board.h"
#include "radio_params.h"

#define HELLO_TEXT      "hello haven"
#define HELLO_PERIOD_MS 1000

static RadioEvents_t events;

/* Po wysłaniu ramki radio FSK zostaje w nadawaniu i emituje nośną, więc trzeba je uśpić. */
static void on_tx_done(void)    { Radio.Sleep(); HAL_GPIO_TogglePin(LED1_GPIO_Port, LED1_Pin); }
static void on_tx_timeout(void) { Radio.Sleep(); }

void app_main(void)
{
    BoardInitMcu();

    events.TxDone    = on_tx_done;
    events.TxTimeout = on_tx_timeout;
    Radio.Init(&events);
    HAL_NVIC_SetPriority(RTC_IRQn, 1, 0);   // jak w lab_radio_tx
    Radio.SetChannel(RF_FREQUENCY);
    Radio.SetTxConfig(MODEM_FSK, TX_OUTPUT_POWER, FSK_FDEV, 0, FSK_DATARATE, 0,
                      FSK_PREAMBLE_LENGTH, FSK_FIX_LENGTH_PAYLOAD_ON, FSK_CRC_ON,
                      0, 0, false, 3000);

    static uint8_t msg[] = HELLO_TEXT;
    while (1) {
        Radio.Send(msg, sizeof(msg) - 1);
        DelayMs(HELLO_PERIOD_MS);
    }
}
