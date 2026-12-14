#include "rg_crypto.h"

#include <string.h>
#include "main.h"

#define MIC_LEN     8u
#define NONCE_LEN   13u
#define RG_HAL_TIMEOUT_MS 100u

static CRYP_HandleTypeDef hcryp;
static HASH_HandleTypeDef hhash;
static RNG_HandleTypeDef  hrng;
static uint32_t aes_key_words[4];       /* klucz w formacie HAL: słowa big-endian */
static bool initialized;

/* ------------------------------------------------------------------ MSP: zegary peryferiów */

void HAL_CRYP_MspInit(CRYP_HandleTypeDef *h)  { (void)h; __HAL_RCC_AES_CLK_ENABLE(); }
void HAL_HASH_MspInit(HASH_HandleTypeDef *h)  { (void)h; __HAL_RCC_HASH_CLK_ENABLE(); }
void HAL_RNG_MspInit(RNG_HandleTypeDef *h)
{
    (void)h;
    /* RNG wymaga zegara 48 MHz: włączamy HSI48 i wybieramy go jako źródło. */
    RCC_OscInitTypeDef osc = {0};
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSI48;
    osc.HSI48State = RCC_HSI48_ON;
    osc.PLL.PLLState = RCC_PLL_NONE;
    HAL_RCC_OscConfig(&osc);

    RCC_PeriphCLKInitTypeDef clk = {0};
    clk.PeriphClockSelection = RCC_PERIPHCLK_RNG;
    clk.RngClockSelection = RCC_RNGCLKSOURCE_HSI48;
    HAL_RCCEx_PeriphCLKConfig(&clk);
    __HAL_RCC_RNG_CLK_ENABLE();
}

/* ------------------------------------------------------------------ inicjalizacja */

int rg_crypto_init(void)
{
    hcryp.Instance = AES;
    hcryp.Init.DataType = CRYP_BYTE_SWAP;               /* dane jako strumień bajtów */
    hcryp.Init.KeySize = CRYP_KEYSIZE_128B;
    hcryp.Init.pKey = aes_key_words;
    hcryp.Init.Algorithm = CRYP_AES_ECB;                /* pojedyncze bloki; CCM składamy sami */
    hcryp.Init.DataWidthUnit = CRYP_DATAWIDTHUNIT_BYTE;
    hcryp.Init.KeyIVConfigSkip = CRYP_KEYIVCONFIG_ALWAYS; /* klucz ładowany przy każdym wywołaniu */
    hcryp.Init.KeyMode = CRYP_KEYMODE_NORMAL;
    if (HAL_CRYP_Init(&hcryp) != HAL_OK) {
        return RG_CRYPTO_ERR;
    }

    hrng.Instance = RNG;
    hrng.Init.ClockErrorDetection = RNG_CED_ENABLE;
    if (HAL_RNG_Init(&hrng) != HAL_OK) {
        return RG_CRYPTO_ERR;
    }

    initialized = true;
    return RG_CRYPTO_OK;
}

/* ------------------------------------------------------------------ AES */

int rg_aes128_encrypt_block(const uint8_t key[16], const uint8_t in[16], uint8_t out[16])
{
    uint32_t in_w[4], out_w[4];                         /* HAL wymaga wyrównania do słowa */

    for (int i = 0; i < 4; i++) {
        aes_key_words[i] = ((uint32_t)key[4 * i] << 24) | ((uint32_t)key[4 * i + 1] << 16) |
                           ((uint32_t)key[4 * i + 2] << 8) | key[4 * i + 3];
    }
    memcpy(in_w, in, 16);
    HAL_StatusTypeDef st = HAL_CRYP_Encrypt(&hcryp, in_w, 16, out_w, RG_HAL_TIMEOUT_MS);
    memcpy(out, out_w, 16);
    rg_wipe(aes_key_words, sizeof(aes_key_words));
    rg_wipe(in_w, sizeof(in_w));
    rg_wipe(out_w, sizeof(out_w));
    return st == HAL_OK ? RG_CRYPTO_OK : RG_CRYPTO_ERR;
}

/* ------------------------------------------------------------------ AES-CCM (RFC 3610), M = 8, L = 2 */

static void xor_block(uint8_t *dst, const uint8_t *src, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        dst[i] ^= src[i];
    }
}

/* CBC-MAC z B0, AAD (z 2-bajtowym prefiksem długości) i wiadomości. Zwraca pełny blok X. */
static int ccm_cbc_mac(const uint8_t key[16], const uint8_t nonce[13],
                       const uint8_t *aad, size_t aad_len,
                       const uint8_t *msg, size_t msg_len, uint8_t x[16])
{
    uint8_t block[16];
    int rc;

    /* B0 = flagi | nonce | długość wiadomości (2 B) */
    block[0] = (uint8_t)((aad_len ? 0x40 : 0x00) | (((MIC_LEN - 2) / 2) << 3) | (2 - 1));
    memcpy(&block[1], nonce, NONCE_LEN);
    block[14] = (uint8_t)(msg_len >> 8);
    block[15] = (uint8_t)msg_len;
    if ((rc = rg_aes128_encrypt_block(key, block, x)) != RG_CRYPTO_OK) {
        return rc;
    }

    /* AAD: 2 B długości + dane, dopełnione zerami do pełnych bloków */
    if (aad_len) {
        size_t pos = 0, first = aad_len < 14 ? aad_len : 14;
        memset(block, 0, 16);
        block[0] = (uint8_t)(aad_len >> 8);
        block[1] = (uint8_t)aad_len;
        memcpy(&block[2], aad, first);
        pos = first;
        xor_block(x, block, 16);
        if ((rc = rg_aes128_encrypt_block(key, x, x)) != RG_CRYPTO_OK) {
            return rc;
        }
        while (pos < aad_len) {
            size_t n = aad_len - pos < 16 ? aad_len - pos : 16;
            memset(block, 0, 16);
            memcpy(block, aad + pos, n);
            pos += n;
            xor_block(x, block, 16);
            if ((rc = rg_aes128_encrypt_block(key, x, x)) != RG_CRYPTO_OK) {
                return rc;
            }
        }
    }

    /* wiadomość, dopełniona zerami */
    for (size_t pos = 0; pos < msg_len; pos += 16) {
        size_t n = msg_len - pos < 16 ? msg_len - pos : 16;
        memset(block, 0, 16);
        memcpy(block, msg + pos, n);
        xor_block(x, block, 16);
        if ((rc = rg_aes128_encrypt_block(key, x, x)) != RG_CRYPTO_OK) {
            return rc;
        }
    }
    rg_wipe(block, sizeof(block));
    return RG_CRYPTO_OK;
}

/* Strumień CTR: blok A_i = 0x01 | nonce | i (2 B). Dla i = 0 daje S0 do maskowania MIC. */
static int ccm_ctr_block(const uint8_t key[16], const uint8_t nonce[13], uint16_t i, uint8_t s[16])
{
    uint8_t a[16];
    a[0] = 2 - 1;
    memcpy(&a[1], nonce, NONCE_LEN);
    a[14] = (uint8_t)(i >> 8);
    a[15] = (uint8_t)i;
    return rg_aes128_encrypt_block(key, a, s);
}

static int ccm_ctr_xor(const uint8_t key[16], const uint8_t nonce[13], const uint8_t *in, size_t len, uint8_t *out)
{
    uint8_t s[16];
    for (size_t pos = 0, i = 1; pos < len; pos += 16, i++) {
        size_t n = len - pos < 16 ? len - pos : 16;
        int rc = ccm_ctr_block(key, nonce, (uint16_t)i, s);
        if (rc != RG_CRYPTO_OK) {
            return rc;
        }
        for (size_t k = 0; k < n; k++) {
            out[pos + k] = in[pos + k] ^ s[k];
        }
    }
    rg_wipe(s, sizeof(s));
    return RG_CRYPTO_OK;
}

int rg_ccm_seal(const uint8_t key[16], const uint8_t nonce[13],
                const uint8_t *aad, size_t aad_len,
                const uint8_t *pt, size_t pt_len, uint8_t *out)
{
    uint8_t x[16], s0[16];
    int rc;

    if (pt_len > 0xFFFF || aad_len >= 0xFF00) {
        return RG_CRYPTO_ERR;
    }
    if ((rc = ccm_cbc_mac(key, nonce, aad, aad_len, pt, pt_len, x)) != RG_CRYPTO_OK ||
        (rc = ccm_ctr_block(key, nonce, 0, s0)) != RG_CRYPTO_OK ||
        (rc = ccm_ctr_xor(key, nonce, pt, pt_len, out)) != RG_CRYPTO_OK) {
        return rc;
    }
    for (size_t i = 0; i < MIC_LEN; i++) {
        out[pt_len + i] = x[i] ^ s0[i];
    }
    rg_wipe(x, sizeof(x));
    rg_wipe(s0, sizeof(s0));
    return RG_CRYPTO_OK;
}

int rg_ccm_open(const uint8_t key[16], const uint8_t nonce[13],
                const uint8_t *aad, size_t aad_len,
                const uint8_t *in, size_t in_len, uint8_t *pt_out)
{
    uint8_t x[16], s0[16], mic[MIC_LEN];
    int rc;

    if (in_len < MIC_LEN || in_len - MIC_LEN > 0xFFFF || aad_len >= 0xFF00) {
        return RG_CRYPTO_ERR;
    }
    size_t pt_len = in_len - MIC_LEN;
    if ((rc = ccm_ctr_xor(key, nonce, in, pt_len, pt_out)) != RG_CRYPTO_OK ||
        (rc = ccm_cbc_mac(key, nonce, aad, aad_len, pt_out, pt_len, x)) != RG_CRYPTO_OK ||
        (rc = ccm_ctr_block(key, nonce, 0, s0)) != RG_CRYPTO_OK) {
        rg_wipe(pt_out, pt_len);
        return rc;
    }
    for (size_t i = 0; i < MIC_LEN; i++) {
        mic[i] = x[i] ^ s0[i];
    }
    bool ok = rg_ct_equal(mic, in + pt_len, MIC_LEN);
    rg_wipe(x, sizeof(x));
    rg_wipe(s0, sizeof(s0));
    if (!ok) {
        rg_wipe(pt_out, pt_len);        /* niezweryfikowany tekst jawny nigdy nie wychodzi */
        return RG_CRYPTO_AUTH;
    }
    return RG_CRYPTO_OK;
}

/* ------------------------------------------------------------------ HMAC-SHA256 */

int rg_hmac_sha256(const uint8_t *key, size_t key_len, const uint8_t *msg, size_t msg_len, uint8_t out[32])
{
    HAL_HASH_DeInit(&hhash);
    hhash.Init.DataType = HASH_DATATYPE_8B;
    hhash.Init.KeySize = (uint32_t)key_len;
    hhash.Init.pKey = (uint8_t *)key;
    if (HAL_HASH_Init(&hhash) != HAL_OK) {
        return RG_CRYPTO_ERR;
    }
    HAL_StatusTypeDef st = HAL_HMACEx_SHA256_Start(&hhash, msg, (uint32_t)msg_len, out, RG_HAL_TIMEOUT_MS);
    hhash.Init.pKey = NULL;
    return st == HAL_OK ? RG_CRYPTO_OK : RG_CRYPTO_ERR;
}

/* ------------------------------------------------------------------ RNG, UID, narzędzia */

int rg_random(uint8_t *buf, size_t len)
{
    while (len) {
        uint32_t w;
        if (HAL_RNG_GenerateRandomNumber(&hrng, &w) != HAL_OK) {
            return RG_CRYPTO_ERR;
        }
        size_t n = len < 4 ? len : 4;
        memcpy(buf, &w, n);
        buf += n;
        len -= n;
    }
    return RG_CRYPTO_OK;
}

uint32_t rg_random_u32(void)
{
    uint32_t w = 0;
    rg_random((uint8_t *)&w, sizeof(w));
    return w;
}

void rg_uid(uint8_t out[12])
{
    uint32_t w[3] = { HAL_GetUIDw0(), HAL_GetUIDw1(), HAL_GetUIDw2() };
    for (int i = 0; i < 3; i++) {
        out[4 * i]     = (uint8_t)(w[i] >> 24);
        out[4 * i + 1] = (uint8_t)(w[i] >> 16);
        out[4 * i + 2] = (uint8_t)(w[i] >> 8);
        out[4 * i + 3] = (uint8_t)w[i];
    }
}

bool rg_ct_equal(const uint8_t *a, const uint8_t *b, size_t len)
{
    uint8_t diff = 0;
    for (size_t i = 0; i < len; i++) {
        diff |= a[i] ^ b[i];
    }
    return diff == 0;
}

void rg_wipe(void *p, size_t len)
{
    volatile uint8_t *v = (volatile uint8_t *)p;
    while (len--) {
        *v++ = 0;
    }
}
