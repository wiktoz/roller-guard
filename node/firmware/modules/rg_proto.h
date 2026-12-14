#ifndef RG_PROTO_H
#define RG_PROTO_H

/*
 * Protokół radiowy Roller Guard v1 po stronie czujnika. Specyfikacja: docs/02-protokol.md.
 * Odpowiednik biblioteki gateway/proto (Python). Zgodność sprawdza samotest (rg_selftest)
 * na wektorach z common/rg_test_vectors.h.
 */

#include <stdbool.h>
#include <stdint.h>
#include "rg_protocol.h"

typedef enum {
    RG_OK = 0,
    /* odrzucone przed kryptografią */
    RG_E_LENGTH, RG_E_FOREIGN, RG_E_VERSION, RG_E_CLASS, RG_E_TTL, RG_E_ROUTE,
    /* stan sesji */
    RG_E_SESSION, RG_E_REPLAY,
    /* po kryptografii */
    RG_E_AUTH, RG_E_MESSAGE, RG_E_STALE,
    RG_E_CRYPTO,                        /* błąd sprzętu kryptograficznego */
} rg_err_t;

const char *rg_err_str(rg_err_t e);

/* ------------------------------------------------------------------ ramka */

typedef struct {
    uint8_t  version;
    uint8_t  fclass;
    uint8_t  net_id;
    uint16_t src;
    uint16_t dst;
    uint32_t fcnt;
    uint8_t  sid;
    uint8_t  ttl;
} rg_header_t;

void     rg_header_pack(const rg_header_t *h, uint8_t out[RG_HDR_LEN]);
void     rg_header_unpack(const uint8_t in[RG_HDR_LEN], rg_header_t *h);

/* Walidacja bez klucza: długość, sieć, wersja, klasa, ttl. */
rg_err_t rg_frame_check(const uint8_t *frame, uint32_t len, rg_header_t *h);

/* ------------------------------------------------------------------ JOIN */

typedef struct {
    uint8_t  nonce_g[RG_JOIN_NONCE_LEN];
    uint16_t poll_interval_s;
    uint8_t  flags;                     /* RG_GF_* */
    uint32_t t_net;                     /* czas sieci na końcu nadawania JOIN_ACK (przy RG_GF_HOP) */
} rg_join_accept_t;

rg_err_t rg_join_build_request(const uint8_t k_node[RG_KEY_LEN], uint16_t node,
                               const uint8_t nonce_n[RG_JOIN_NONCE_LEN], const uint8_t uid[RG_UID_LEN],
                               uint16_t fw_version, uint8_t out[RG_FRAME_LEN]);

rg_err_t rg_join_open_accept(const uint8_t k_node[RG_KEY_LEN], uint16_t node,
                             const uint8_t nonce_n[RG_JOIN_NONCE_LEN], const uint8_t frame[RG_FRAME_LEN],
                             rg_join_accept_t *out);

rg_err_t rg_derive_session(const uint8_t k_node[RG_KEY_LEN], uint16_t node,
                           const uint8_t nonce_n[RG_JOIN_NONCE_LEN], const uint8_t nonce_g[RG_JOIN_NONCE_LEN],
                           uint8_t k_s[RG_KEY_LEN], uint8_t *sid);

/* ------------------------------------------------------------------ wiadomości DATA */

typedef struct {
    uint16_t event_id;
    uint8_t  count;                                 /* 1..RG_EVENT_MAX_PULSES */
    int32_t  t_first_ms;                            /* zegar sesji, może być ujemny */
    uint16_t deltas_ms[RG_EVENT_MAX_PULSES - 1];
} rg_event_t;

typedef struct {
    uint16_t event_id;
    uint8_t  opened;
    int32_t  t_change_ms;
} rg_tamper_t;

typedef struct {
    uint32_t poll_fcnt;
    uint32_t pulse_total;
    uint16_t last_event_id;
    uint8_t  pending;
    int8_t   rssi_poll;
    int8_t   noise_floor;
    uint32_t uptime_s;
} rg_status_t;

typedef struct {
    uint32_t acked_fcnt;
    uint16_t event_id;
} rg_ack_t;

typedef struct {
    uint8_t cmd;
    uint8_t arg;
} rg_cmd_t;

typedef struct {
    uint8_t  type;                      /* RG_MSG_* */
    uint8_t  flags;                     /* RG_NF_* albo RG_GF_* */
    uint32_t t_ms;                      /* czas nadawcy od początku sesji */
    union {
        rg_event_t  event;
        rg_tamper_t tamper;
        rg_status_t status;
        rg_ack_t    ack;
        rg_cmd_t    cmd;
    } u;
} rg_msg_t;

rg_err_t rg_msg_encode(const rg_msg_t *m, uint8_t out[RG_PAYLOAD_LEN]);
rg_err_t rg_msg_decode(const uint8_t in[RG_PAYLOAD_LEN], rg_msg_t *m);

/* ------------------------------------------------------------------ sesja */

typedef struct {
    bool     active;
    uint8_t  key[RG_KEY_LEN];
    uint8_t  sid;
    uint16_t local;
    uint16_t peer;
    uint32_t started_ms;                /* HAL_GetTick() w chwili startu sesji */
    uint32_t tx_fcnt;                   /* ostatnio nadany */
    uint32_t rx_fcnt;                   /* ostatnio przyjęty */
    int32_t  offset_ms;                 /* śledzone przesunięcie zegara drugiej strony */
    uint32_t rx_count;
} rg_session_t;

void     rg_session_start(rg_session_t *s, const uint8_t key[RG_KEY_LEN], uint8_t sid,
                          uint16_t local, uint16_t peer, uint32_t now_ms);
void     rg_session_clear(rg_session_t *s);
uint32_t rg_session_elapsed(const rg_session_t *s, uint32_t now_ms);

/* Ustawia m->t_ms, zużywa nowy fcnt. */
rg_err_t rg_session_seal(rg_session_t *s, rg_msg_t *m, uint32_t now_ms, uint8_t out[RG_FRAME_LEN]);

/* Kolejność sprawdzeń jak w docs/02-protokol.md rozdz. 7. Stan zmienia się tylko po przyjęciu ramki. */
rg_err_t rg_session_open(rg_session_t *s, const uint8_t frame[RG_FRAME_LEN], uint32_t now_ms,
                         rg_header_t *h, rg_msg_t *m);

/* ------------------------------------------------------------------ skakanie po kanałach (rozdz. 8.5)
 * Odpowiednik gateway/proto/hop.py; zgodność sprawdza samotest (wektory TV_HOP_*). */
#define RG_HOP_NONE 0xFFu

/* Kanał slotu: uint32_be(AES_{K_hop}("RGHOP" | slot BE | 0 x7)[0..3]) mod RG_HOP_CHANNELS.
 * RG_HOP_NONE przy błędzie sprzętu AES. */
uint8_t  rg_hop_channel(const uint8_t k_hop[RG_KEY_LEN], uint32_t slot);

/* Ile poczekać, żeby nadawanie zaczęło się w oknie [GUARD, SLOT - GUARD - reply_ms) slotu. */
uint32_t rg_hop_tx_delay_ms(uint32_t t_net, uint32_t reply_ms);

/* Zegar sieci węzła (to samo w gateway/proto/hop.py, NodeClock; opis: docs/02-protokol.md, 8.5).
 * Start z t_net z JOIN_ACK; każda przyjęta ramka bramki daje pomiar t_net0 + t_ms + czas nadawania.
 * - przesunięcie: korekta pełna, ale najwyżej RG_HOP_MAX_CORR_MS na ramkę (ramka opóźniona przez
 *   atakującego nie przestawi zegara dowolnie);
 * - tempo: zegar MSI węzła spieszy się o ~0,9 % (45 ms na 5 s). Bez korekty tempa 2-3 zgubione
 *   odpytania wyprowadzały węzeł poza margines slotu. Szacowane z połowy błędu na ramkę, tylko gdy
 *   odstęp >= 1 slot i błąd <= RG_HOP_GUARD_MS, ograniczone do ±RG_HOP_MAX_DRIFT_PPM. */
typedef struct {
    bool     active;
    uint32_t t_net0;        /* czas sieci na starcie sesji (z JOIN_ACK) */
    uint32_t a_net;         /* kotwica: czas sieci w chwili a_local */
    uint32_t a_local;
    int32_t  rate_ppm;      /* o ile szybciej (+) płynie czas sieci niż zegar węzła */
} rg_netclock_t;

void     rg_netclock_start(rg_netclock_t *c, uint32_t t_net0, uint32_t local_ms);
uint32_t rg_netclock_now(const rg_netclock_t *c, uint32_t local_ms);
/* Zwraca zastosowaną korektę [ms]. */
int32_t  rg_netclock_update(rg_netclock_t *c, uint32_t local_ms, uint32_t gw_t_ms, uint32_t airtime_ms);

#endif /* RG_PROTO_H */
