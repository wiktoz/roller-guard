#ifndef RG_CRYPTO_H
#define RG_CRYPTO_H

/*
 * Kryptografia czujnika na sprzęcie STM32U545:
 *   - AES (akcelerator sprzętowy): szyfrowanie bloków AES-128,
 *     z których złożony jest AES-CCM według RFC 3610 (nonce 13 B, MIC 8 B),
 *   - HASH (akcelerator sprzętowy): HMAC-SHA256 (KDF klucza sesyjnego),
 *   - RNG (sprzętowy generator liczb losowych): nonce JOIN, losowe odstępy,
 *   - UID (96 b): tożsamość urządzenia.
 * Wszystko wywoływane wyłącznie z pętli głównej, nie z przerwań.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define RG_CRYPTO_OK      0
#define RG_CRYPTO_ERR    -1     /* błąd sprzętu / parametrów */
#define RG_CRYPTO_AUTH   -2     /* MIC się nie zgadza */

int  rg_crypto_init(void);

int  rg_aes128_encrypt_block(const uint8_t key[16], const uint8_t in[16], uint8_t out[16]);

/* out = szyfrogram (pt_len B) || MIC (8 B) */
int  rg_ccm_seal(const uint8_t key[16], const uint8_t nonce[13],
                 const uint8_t *aad, size_t aad_len,
                 const uint8_t *pt, size_t pt_len, uint8_t *out);

/* in = szyfrogram || MIC; pt_out ma in_len - 8 B. Przy RG_CRYPTO_AUTH pt_out jest wyzerowany. */
int  rg_ccm_open(const uint8_t key[16], const uint8_t nonce[13],
                 const uint8_t *aad, size_t aad_len,
                 const uint8_t *in, size_t in_len, uint8_t *pt_out);

int  rg_hmac_sha256(const uint8_t *key, size_t key_len, const uint8_t *msg, size_t msg_len, uint8_t out[32]);

int  rg_random(uint8_t *buf, size_t len);
uint32_t rg_random_u32(void);

void rg_uid(uint8_t out[12]);

/* Porównanie w stałym czasie (nie zdradza, na którym bajcie jest różnica). */
bool rg_ct_equal(const uint8_t *a, const uint8_t *b, size_t len);

/* Zerowanie, którego kompilator nie usunie. */
void rg_wipe(void *p, size_t len);

#endif /* RG_CRYPTO_H */
