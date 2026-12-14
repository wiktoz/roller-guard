#include "rg_selftest.h"

#include <string.h>
#include "console.h"
#include "rg_crypto.h"
#include "rg_proto.h"
#include "rg_test_vectors.h"

static int failures;

static void check(bool ok, const char *what)
{
    LOG("  %s  %s", ok ? "OK  " : "FAIL", what);
    if (!ok) {
        failures++;
    }
}

static void test_ccm(void)
{
    uint8_t out[sizeof(TV_RFC3610_CT)], pt[sizeof(TV_RFC3610_PT)], bad[sizeof(TV_RFC3610_CT)];

    int rc = rg_ccm_seal(TV_RFC3610_KEY, TV_RFC3610_NONCE, TV_RFC3610_AAD, sizeof(TV_RFC3610_AAD),
                         TV_RFC3610_PT, sizeof(TV_RFC3610_PT), out);
    check(rc == RG_CRYPTO_OK && memcmp(out, TV_RFC3610_CT, sizeof(out)) == 0, "AES-CCM szyfrowanie (RFC 3610 #1)");

    rc = rg_ccm_open(TV_RFC3610_KEY, TV_RFC3610_NONCE, TV_RFC3610_AAD, sizeof(TV_RFC3610_AAD),
                     TV_RFC3610_CT, sizeof(TV_RFC3610_CT), pt);
    check(rc == RG_CRYPTO_OK && memcmp(pt, TV_RFC3610_PT, sizeof(pt)) == 0, "AES-CCM odszyfrowanie (RFC 3610 #1)");

    memcpy(bad, TV_RFC3610_CT, sizeof(bad));
    bad[3] ^= 0x01;
    rc = rg_ccm_open(TV_RFC3610_KEY, TV_RFC3610_NONCE, TV_RFC3610_AAD, sizeof(TV_RFC3610_AAD), bad, sizeof(bad), pt);
    check(rc == RG_CRYPTO_AUTH, "AES-CCM odrzuca zmieniony szyfrogram");

    memcpy(bad, TV_RFC3610_CT, sizeof(bad));
    bad[sizeof(bad) - 1] ^= 0x80;
    rc = rg_ccm_open(TV_RFC3610_KEY, TV_RFC3610_NONCE, TV_RFC3610_AAD, sizeof(TV_RFC3610_AAD), bad, sizeof(bad), pt);
    check(rc == RG_CRYPTO_AUTH, "AES-CCM odrzuca zmieniony MIC");
}

static void test_hmac(void)
{
    uint8_t mac[32];
    int rc = rg_hmac_sha256(TV_RFC4231_KEY, sizeof(TV_RFC4231_KEY), TV_RFC4231_DATA, sizeof(TV_RFC4231_DATA), mac);
    check(rc == RG_CRYPTO_OK && memcmp(mac, TV_RFC4231_MAC, 32) == 0, "HMAC-SHA256 (RFC 4231 #2)");
}

static void test_rng(void)
{
    uint8_t a[16], b[16], zero[16] = {0};
    bool ok = rg_random(a, sizeof(a)) == RG_CRYPTO_OK && rg_random(b, sizeof(b)) == RG_CRYPTO_OK;
    check(ok && memcmp(a, b, 16) != 0 && memcmp(a, zero, 16) != 0, "TRNG daje różne, niezerowe bloki");
}

static void test_join(uint8_t k_s[RG_KEY_LEN], uint8_t *sid)
{
    uint8_t frame[RG_FRAME_LEN], bad[RG_FRAME_LEN], other_n[RG_JOIN_NONCE_LEN];
    rg_join_accept_t acc;

    rg_err_t e = rg_join_build_request(TV_K_NODE, TV_NODE_ADDR, TV_NONCE_N, TV_UID, TV_FW_VERSION, frame);
    check(e == RG_OK && memcmp(frame, TV_JOIN_REQ, RG_FRAME_LEN) == 0, "JOIN_REQ zgodny z bramką");

    e = rg_join_open_accept(TV_K_NODE, TV_NODE_ADDR, TV_NONCE_N, TV_JOIN_ACK, &acc);
    check(e == RG_OK && memcmp(acc.nonce_g, TV_NONCE_G, RG_JOIN_NONCE_LEN) == 0
          && acc.poll_interval_s == TV_POLL_INTERVAL_S && acc.flags == (RG_GF_ARMED | RG_GF_HOP)
          && acc.t_net == TV_T_NET, "JOIN_ACK przyjęty (z czasem sieci)");

    memcpy(other_n, TV_NONCE_N, sizeof(other_n));
    other_n[0] ^= 1;
    e = rg_join_open_accept(TV_K_NODE, TV_NODE_ADDR, other_n, TV_JOIN_ACK, &acc);
    check(e == RG_E_AUTH, "JOIN_ACK na inne żądanie odrzucony (echo nonce_n)");

    memcpy(bad, TV_JOIN_ACK, sizeof(bad));
    bad[RG_HDR_LEN] ^= 1;                                   /* nonce_g jest w AAD */
    e = rg_join_open_accept(TV_K_NODE, TV_NODE_ADDR, TV_NONCE_N, bad, &acc);
    check(e == RG_E_AUTH, "JOIN_ACK ze zmienionym nonce_g odrzucony");

    e = rg_join_open_accept(TV_K_NODE, TV_NODE_ADDR + 1, TV_NONCE_N, TV_JOIN_ACK, &acc);
    check(e == RG_E_ROUTE, "JOIN_ACK do innego węzła odrzucony");

    e = rg_derive_session(TV_K_NODE, TV_NODE_ADDR, TV_NONCE_N, TV_NONCE_G, k_s, sid);
    check(e == RG_OK && memcmp(k_s, TV_K_SESSION, RG_KEY_LEN) == 0 && *sid == TV_SID, "K_s i sid zgodne z bramką");
}

static void test_session(const uint8_t k_s[RG_KEY_LEN], uint8_t sid)
{
    rg_session_t s;
    rg_header_t h;
    rg_msg_t m;
    uint8_t frame[RG_FRAME_LEN];
    rg_err_t e;

    /* Scenariusz z rg_test_vectors.h: zegar sesji węzła startuje w t = 0. */
    rg_session_start(&s, k_s, sid, TV_NODE_ADDR, RG_ADDR_GATEWAY, 0);

    e = rg_session_open(&s, TV_POLL, 1000, &h, &m);
    check(e == RG_OK && m.type == RG_MSG_POLL && m.flags == RG_GF_ARMED && h.fcnt == 1, "POLL od bramki przyjęty");

    memset(&m, 0, sizeof(m));
    m.type = RG_MSG_STATUS;
    m.flags = RG_NF_ARMED | RG_NF_RESPONSE;
    m.u.status = (rg_status_t){ .poll_fcnt = 1, .pulse_total = 3, .last_event_id = 1, .pending = 0,
                                .rssi_poll = -61, .noise_floor = -112, .uptime_s = 42 };
    e = rg_session_seal(&s, &m, 1234, frame);
    check(e == RG_OK && memcmp(frame, TV_STATUS, RG_FRAME_LEN) == 0, "STATUS zgodny z bramką");

    memset(&m, 0, sizeof(m));
    m.type = RG_MSG_EVENT;
    m.flags = RG_NF_ARMED | RG_NF_LOCAL_ALARM;
    m.u.event = (rg_event_t){ .event_id = 1, .count = 3, .t_first_ms = 800, .deltas_ms = { 150, 140 } };
    e = rg_session_seal(&s, &m, 1500, frame);
    check(e == RG_OK && memcmp(frame, TV_EVENT, RG_FRAME_LEN) == 0, "EVENT zgodny z bramką");

    e = rg_session_open(&s, TV_ACK, 1600, &h, &m);
    check(e == RG_OK && m.type == RG_MSG_ACK && m.u.ack.acked_fcnt == 2 && m.u.ack.event_id == 1, "ACK od bramki przyjęty");

    e = rg_session_open(&s, TV_POLL, 1700, &h, &m);
    check(e == RG_E_REPLAY, "powtórzony POLL odrzucony (fcnt)");

    /* Ataki na świeżej sesji, żeby licznik nie zasłaniał kolejnych sprawdzeń. */
    for (unsigned i = 0; i < RG_FRAME_LEN; i++) {
        if (i == RG_HDR_LEN - 1) {
            continue;                                       /* ttl nie jest uwierzytelniany (retransmisja) */
        }
        uint8_t bad[RG_FRAME_LEN];
        memcpy(bad, TV_POLL, sizeof(bad));
        bad[i] ^= 0x01;
        rg_session_start(&s, k_s, sid, TV_NODE_ADDR, RG_ADDR_GATEWAY, 0);
        if (rg_session_open(&s, bad, 1000, &h, &m) == RG_OK || s.rx_fcnt != 0) {
            LOG("  zmiana bajtu %u przeszła!", i);
            check(false, "każdy zmieniony bajt odrzucony");
            break;
        }
        if (i == RG_FRAME_LEN - 1) {
            check(true, "każdy zmieniony bajt (poza ttl) odrzucony");
        }
    }

    rg_session_start(&s, k_s, sid, TV_NODE_ADDR, RG_ADDR_GATEWAY, 0);
    e = rg_session_open(&s, TV_POLL, 1000 + RG_TIME_WINDOW_MS + 500, &h, &m);
    check(e == RG_E_STALE && s.rx_fcnt == 0, "spóźniony POLL odrzucony (RollJam), stan bez zmian");
    e = rg_session_open(&s, TV_POLL, 1100, &h, &m);
    check(e == RG_OK, "ten sam POLL na czas przyjęty");

    rg_session_start(&s, k_s, sid ^ 0x01, TV_NODE_ADDR, RG_ADDR_GATEWAY, 0);
    e = rg_session_open(&s, TV_POLL, 1000, &h, &m);
    check(e == RG_E_SESSION, "ramka ze starej sesji odrzucona (sid)");

    rg_session_clear(&s);
}

static void test_hop(void)
{
    bool ok = true;
    for (unsigned i = 0; i < TV_HOP_N; i++) {
        const uint8_t *b = &TV_HOP_SLOTS_BE[4 * i];
        uint32_t slot = ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | ((uint32_t)b[2] << 8) | b[3];
        ok = ok && rg_hop_channel(TV_K_HOP, slot) == TV_HOP_CHANNELS[i];
    }
    check(ok, "kanały skakania zgodne z bramką");

    check(rg_hop_tx_delay_ms(7000, 0) == RG_HOP_GUARD_MS && rg_hop_tx_delay_ms(7500, 0) == 0
          && rg_hop_tx_delay_ms(7000 + RG_HOP_SLOT_MS - RG_HOP_GUARD_MS, 0) == 2 * RG_HOP_GUARD_MS,
          "okno nadawania w slocie");

    rg_netclock_t c;
    rg_netclock_start(&c, 50000, 1000);
    int32_t a = rg_netclock_update(&c, 6000, 4950 - 9, 9);          /* zegar węzła spieszy się o 1 % */
    int32_t r1 = c.rate_ppm;
    int32_t b2 = rg_netclock_update(&c, 7000, 5950 - 1500, 0);      /* ramka opóźniona o 1,5 s */
    check(a == -50 && r1 == -5000 && b2 == -RG_HOP_MAX_CORR_MS && c.rate_ppm == r1,
          "zegar sieci: korekta, tempo, limit przesunięcia");

    /* Zegar węzła +0,9 % (jak MSI na płytce): 8 odpytań co 5 s, potem 6 zgubionych. Te same liczby
     * co gateway/tests/test_hop.py, test_node_clock_survives_lost_polls_after_learning_rate. */
    rg_netclock_start(&c, 1000000, 0);
    for (uint32_t k = 1; k <= 8; k++) {
        rg_netclock_update(&c, 5000 * k * 1009 / 1000, 5000 * k - 9, 9);
    }
    uint32_t real = 5000 * 8 + 6 * 5000 + 700;
    int32_t err = (int32_t)(rg_netclock_now(&c, real * 1009 / 1000) - (1000000 + real));
    check(err < RG_HOP_GUARD_MS / 2 && err > -RG_HOP_GUARD_MS / 2, "zegar sieci: tempo dryfu, 6 zgubionych odpytań");
}

bool rg_selftest_run(void)
{
    uint8_t k_s[RG_KEY_LEN], sid = 0;

    failures = 0;
    LOG("Samotest kryptografii i protokołu:");
    test_ccm();
    test_hmac();
    test_rng();
    test_join(k_s, &sid);
    test_session(k_s, sid);
    test_hop();
    rg_wipe(k_s, sizeof(k_s));
    LOG("Samotest: %s (%d błędów)", failures ? "NIEUDANY" : "OK", failures);
    return failures == 0;
}

void rg_selftest_benchmark(void)
{
    enum { N = 200 };
    uint8_t frame[RG_FRAME_LEN], k_s[RG_KEY_LEN], sid, mac[32];
    rg_session_t s;
    rg_msg_t m = { .type = RG_MSG_POLL };
    rg_header_t h;

    rg_derive_session(TV_K_NODE, TV_NODE_ADDR, TV_NONCE_N, TV_NONCE_G, k_s, &sid);
    rg_session_start(&s, k_s, sid, TV_NODE_ADDR, RG_ADDR_GATEWAY, 0);

    uint32_t t0 = HAL_GetTick();
    for (int i = 0; i < N; i++) {
        rg_session_seal(&s, &m, 0, frame);
    }
    uint32_t t_seal = HAL_GetTick() - t0;

    /* open: ta sama ramka na świeżych sesjach (pełna ścieżka z MIC) */
    t0 = HAL_GetTick();
    for (int i = 0; i < N; i++) {
        rg_session_start(&s, k_s, sid, TV_NODE_ADDR, RG_ADDR_GATEWAY, 0);
        rg_session_open(&s, TV_POLL, 1000, &h, &m);
    }
    uint32_t t_open = HAL_GetTick() - t0;

    t0 = HAL_GetTick();
    for (int i = 0; i < N / 10; i++) {
        rg_hmac_sha256(TV_K_NODE, RG_KEY_LEN, TV_JOIN_REQ, 19, mac);   /* 19 B jak wejście KDF */
    }
    uint32_t t_kdf = HAL_GetTick() - t0;

    LOG("Czas (SYSCLK %lu Hz): seal %lu us, open %lu us, KDF %lu us",
        (unsigned long)HAL_RCC_GetSysClockFreq(),
        (unsigned long)(t_seal * 1000 / N), (unsigned long)(t_open * 1000 / N), (unsigned long)(t_kdf * 1000 / (N / 10)));
    rg_session_clear(&s);
    rg_wipe(k_s, sizeof(k_s));
}
