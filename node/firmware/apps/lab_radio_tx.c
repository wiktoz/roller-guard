#include "main.h"
#include "app.h"
#include "board.h"          // biblioteka rfm95: BoardInitMcu(), Radio, DelayMs()
#include "radio_params.h"   // wspólne parametry radia (common/)

static RadioEvents_t events;            // tabela funkcji, które biblioteka woła po zdarzeniach
static volatile uint32_t tx_done_cnt;   // volatile: zmieniane w przerwaniu
static volatile uint32_t tx_timeout_cnt;

static void on_tx_done(void)
{
    Radio.Sleep();
    tx_done_cnt++;
    HAL_GPIO_TogglePin(LED1_GPIO_Port, LED1_Pin);   // mrugnięcie = ramka wysłana
}

static void on_tx_timeout(void)
{
    Radio.Sleep();
    tx_timeout_cnt++;
}

void app_main(void)
{
    BoardInitMcu();                     // RTC + SPI1 + piny radia (BEZ BoardInitPeriph!)

    events.TxDone    = on_tx_done;
    events.TxTimeout = on_tx_timeout;
    Radio.Init(&events);
    /* Fix wyścigu w rfm95-lib: RTC (prio 4) był przerywany przez EXTI z DIO radia (prio 1),
    które w TimerStop() zerują TimerListHead -> NULL w TimerIrqHandler() -> HardFault.
    Ten sam priorytet = przerwania nie przerywają się nawzajem. */
    HAL_NVIC_SetPriority(RTC_IRQn, 1, 0);
    Radio.SetChannel(RF_FREQUENCY);
    Radio.SetTxConfig(MODEM_FSK, TX_OUTPUT_POWER, FSK_FDEV, 0, FSK_DATARATE, 0,
                      FSK_PREAMBLE_LENGTH, FSK_FIX_LENGTH_PAYLOAD_ON, FSK_CRC_ON,
                      0, 0, false, 3000);

    uint8_t msg[] = "HELLO-ROLLER";
    while (1) {
        Radio.Send(msg, sizeof(msg) - 1);   // -1: bez kończącego zera
        DelayMs(1000);
    }
}