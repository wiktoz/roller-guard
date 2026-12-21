/* lab_radio_tx: ramka "HELLO-ROLLER" co 1 s na 868,3 MHz (pierwsze uruchomienie radia). */
#include "main.h"
#include "app.h"
#include "board.h"
#include "radio_params.h"

static RadioEvents_t events;

static void on_tx_done(void)
{
    Radio.Sleep();
    HAL_GPIO_TogglePin(LED1_GPIO_Port, LED1_Pin);
}

static void on_tx_timeout(void)
{
    Radio.Sleep();
}

void app_main(void)
{
    BoardInitMcu();

    events.TxDone    = on_tx_done;
    events.TxTimeout = on_tx_timeout;
    Radio.Init(&events);
    /* RTC i DIO radia z tym samym priorytetem: inaczej DIO przerywa obsługę timera
     * biblioteki rfm95 w połowie i kończy się HardFault. */
    HAL_NVIC_SetPriority(RTC_IRQn, 1, 0);
    Radio.SetChannel(RF_FREQUENCY);
    Radio.SetTxConfig(MODEM_FSK, TX_OUTPUT_POWER, FSK_FDEV, 0, FSK_DATARATE, 0,
                      FSK_PREAMBLE_LENGTH, FSK_FIX_LENGTH_PAYLOAD_ON, FSK_CRC_ON,
                      0, 0, false, 3000);

    uint8_t msg[] = "HELLO-ROLLER";
    while (1) {
        Radio.Send(msg, sizeof(msg) - 1);
        DelayMs(1000);
    }
}
