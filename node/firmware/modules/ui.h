#ifndef UI_H
#define UI_H

/*
 * Diody shieldu. LED4 (PB4) i LED5 (PB5) steruje biblioteka rfm95 jako przełącznik antenowy
 * TX/RX, więc czujnik ich nie używa.
 *
 *   LED1  łącze: miga 2 Hz = JOIN w toku, świeci = sesja aktywna, krótkie błyski = utrata nadzoru
 *   LED2  radio: błysk przy każdej nadanej ramce
 *   LED3  świeci = uzbrojony, miga 5 Hz = alarm lokalny (do rozbrojenia)
 *   IDENTIFY (komenda z centrali): LED1..3 migają razem przez zadany czas
 */

#include <stdbool.h>
#include <stdint.h>

typedef enum { UI_LINK_JOINING, UI_LINK_UP, UI_LINK_LOST } ui_link_t;

void ui_init(void);
void ui_set_link(ui_link_t link);
void ui_set_armed(bool armed);
void ui_set_alarm(bool alarm);
void ui_tx_flash(uint32_t now_ms);
void ui_identify(uint32_t now_ms, uint32_t seconds);
void ui_tick(uint32_t now_ms);

#endif /* UI_H */
