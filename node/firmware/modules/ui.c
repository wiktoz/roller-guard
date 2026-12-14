#include "ui.h"

#include "main.h"

#define TX_FLASH_MS 40u

static ui_link_t link = UI_LINK_JOINING;
static bool armed, alarm;
static uint32_t tx_flash_until, identify_until;

static void led(GPIO_TypeDef *port, uint16_t pin, bool on)
{
    HAL_GPIO_WritePin(port, pin, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void ui_init(void)
{
    led(LED1_GPIO_Port, LED1_Pin, false);
    led(LED2_GPIO_Port, LED2_Pin, false);
    led(LED3_GPIO_Port, LED3_Pin, false);
}

void ui_set_link(ui_link_t l)       { link = l; }
void ui_set_armed(bool a)           { armed = a; }
void ui_set_alarm(bool a)           { alarm = a; }
void ui_tx_flash(uint32_t now_ms)   { tx_flash_until = now_ms + TX_FLASH_MS; }

void ui_identify(uint32_t now_ms, uint32_t seconds)
{
    identify_until = now_ms + seconds * 1000u;
}

void ui_tick(uint32_t now_ms)
{
    if ((int32_t)(identify_until - now_ms) > 0) {
        bool on = (now_ms / 250u) & 1u;
        led(LED1_GPIO_Port, LED1_Pin, on);
        led(LED2_GPIO_Port, LED2_Pin, on);
        led(LED3_GPIO_Port, LED3_Pin, on);
        return;
    }

    bool l1;
    switch (link) {
    case UI_LINK_UP:      l1 = true; break;
    case UI_LINK_JOINING: l1 = (now_ms / 250u) & 1u; break;
    default:              l1 = (now_ms % 1000u) < 50u; break;
    }
    led(LED1_GPIO_Port, LED1_Pin, l1);
    led(LED2_GPIO_Port, LED2_Pin, (int32_t)(tx_flash_until - now_ms) > 0);
    led(LED3_GPIO_Port, LED3_Pin, alarm ? ((now_ms / 100u) & 1u) : armed);
}
