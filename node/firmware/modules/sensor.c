#include "sensor.h"

#include "main.h"

typedef struct {
    GPIO_TypeDef *port;
    uint16_t      pin;
    GPIO_PinState idle;         /* poziom w spoczynku, ustalony przy starcie */
    bool          active;       /* stan po eliminacji drgań */
    uint32_t      change_ms;    /* początek trwającej zmiany surowego stanu */
    bool          changing;
} input_t;

static input_t inputs[SENSOR_COUNT] = {
    [SENSOR_B1] = { SHIELD_B1_GPIO_Port, SHIELD_B1_Pin },
    [SENSOR_B2] = { SHIELD_B2_GPIO_Port, SHIELD_B2_Pin },
    [SENSOR_B3] = { SHIELD_B3_GPIO_Port, SHIELD_B3_Pin },
};
static uint32_t last_poll_ms;

void sensor_init(void)
{
    for (int i = 0; i < SENSOR_COUNT; i++) {
        inputs[i].idle = HAL_GPIO_ReadPin(inputs[i].port, inputs[i].pin);
        inputs[i].active = false;
        inputs[i].changing = false;
    }
    last_poll_ms = HAL_GetTick();
}

void sensor_poll(uint32_t now_ms, sensor_events_t *ev)
{
    ev->pressed = 0;
    if (now_ms - last_poll_ms < SENSOR_POLL_MS) {
        return;
    }
    last_poll_ms = now_ms;

    for (int i = 0; i < SENSOR_COUNT; i++) {
        input_t *in = &inputs[i];
        bool raw = HAL_GPIO_ReadPin(in->port, in->pin) != in->idle;

        if (raw == in->active) {
            in->changing = false;               /* drganie albo brak zmiany */
            continue;
        }
        if (!in->changing) {
            in->changing = true;
            in->change_ms = now_ms;
            continue;
        }
        if (now_ms - in->change_ms >= SENSOR_DEBOUNCE_MS) {
            in->active = raw;
            in->changing = false;
            if (raw) {
                ev->pressed |= (uint8_t)(1u << i);
                ev->t_press_ms[i] = in->change_ms;
            }
        }
    }
}
