#include "console.h"
#include "stm32u5xx_nucleo.h"

void console_init(void)
{
    COM_InitTypeDef com = {
        .BaudRate   = 115200,
        .WordLength = COM_WORDLENGTH_8B,
        .StopBits   = COM_STOPBITS_1,
        .Parity     = COM_PARITY_NONE,
        .HwFlowCtl  = COM_HWCONTROL_NONE,
    };
    BSP_COM_Init(COM1, &com);
    setvbuf(stdout, NULL, _IONBF, 0);       /* bez buforowania: log widać od razu */
}

void console_hex(const char *label, const uint8_t *data, size_t len)
{
    printf("%s: ", label);
    for (size_t i = 0; i < len; i++) {
        printf("%02X", data[i]);
    }
    printf("\r\n");
}
