/*
 * Program diagnostyczny: samotest kryptografii i protokołu + UID węzła.
 * UID trzeba przypiąć do węzła w ewidencji: tools/provision_node.py --addr N --uid <UID>.
 */
#include "main.h"
#include "app.h"
#include "console.h"
#include "rg_crypto.h"
#include "rg_selftest.h"

void app_main(void)
{
    uint8_t uid[12];

    console_init();
    LOG("Roller Guard: lab_selftest");
    if (rg_crypto_init() != RG_CRYPTO_OK) {
        LOG("rg_crypto_init: BŁĄD");
    }
    rg_uid(uid);
    console_hex("UID", uid, sizeof(uid));

    bool ok = rg_selftest_run();
    rg_selftest_benchmark();

    while (1) {
        /* LED1 = wynik: wolne mruganie OK, szybkie BŁĄD */
        HAL_GPIO_TogglePin(LED1_GPIO_Port, LED1_Pin);
        HAL_Delay(ok ? 1000 : 100);
    }
}
