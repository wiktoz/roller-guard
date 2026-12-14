#include "rg_proto.h"

#include <string.h>
#include "rg_crypto.h"

/* ------------------------------------------------------------------ big-endian */

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}
static uint16_t get16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }
static uint32_t get32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}

static bool all_zero(const uint8_t *p, uint32_t len)
{
    uint8_t acc = 0;
    while (len--) {
        acc |= *p++;
    }
    return acc == 0;
}

const char *rg_err_str(rg_err_t e)
{
    static const char *const names[] = {
        "OK", "LENGTH", "FOREIGN", "VERSION", "CLASS", "TTL", "ROUTE",
        "SESSION", "REPLAY", "AUTH", "MESSAGE", "STALE", "CRYPTO",
    };
    return (unsigned)e < sizeof(names) / sizeof(names[0]) ? names[e] : "?";
}

/* ------------------------------------------------------------------ nagłówek i nonce */

void rg_header_pack(const rg_header_t *h, uint8_t out[RG_HDR_LEN])
{
    out[0] = (uint8_t)((h->version << 4) | (h->fclass & 0x0F));
    out[1] = h->net_id;
    put16(&out[2], h->src);
    put16(&out[4], h->dst);
    put32(&out[6], h->fcnt);
    out[10] = h->sid;
    out[11] = h->ttl;
}

void rg_header_unpack(const uint8_t in[RG_HDR_LEN], rg_header_t *h)
{
    h->version = in[0] >> 4;
    h->fclass = in[0] & 0x0F;
    h->net_id = in[1];
    h->src = get16(&in[2]);
    h->dst = get16(&in[4]);
    h->fcnt = get32(&in[6]);
    h->sid = in[10];
    h->ttl = in[11];
}

static rg_header_t make_header(uint8_t fclass, uint16_t src, uint16_t dst, uint32_t fcnt, uint8_t sid)
{
    rg_header_t h = { RG_VERSION, fclass, RG_NET_ID, src, dst, fcnt, sid, RG_TTL_DEFAULT };
    return h;
}

rg_err_t rg_frame_check(const uint8_t *frame, uint32_t len, rg_header_t *h)
{
    if (len != RG_FRAME_LEN) {
        return RG_E_LENGTH;
    }
    rg_header_unpack(frame, h);
    if (h->net_id != RG_NET_ID) {
        return RG_E_FOREIGN;
    }
    if (h->version != RG_VERSION) {
        return RG_E_VERSION;
    }
    if (h->fclass > RG_CLASS_DATA) {
        return RG_E_CLASS;
    }
    if (h->ttl > RG_TTL_MAX) {
        return RG_E_TTL;
    }
    return RG_OK;
}

static void data_nonce(const rg_header_t *h, uint8_t n[RG_NONCE_LEN])
{
    put16(&n[0], h->src);
    put16(&n[2], h->dst);
    put32(&n[4], h->fcnt);
    n[8] = h->fclass;
    n[9] = h->sid;
    n[10] = n[11] = n[12] = 0;
}

static void join_nonce(const rg_header_t *h, const uint8_t jn[RG_JOIN_NONCE_LEN], uint8_t n[RG_NONCE_LEN])
{
    put16(&n[0], h->src);
    put16(&n[2], h->dst);
    memcpy(&n[4], jn, RG_JOIN_NONCE_LEN);
    n[12] = h->fclass;
}

/* ------------------------------------------------------------------ JOIN */

rg_err_t rg_join_build_request(const uint8_t k_node[RG_KEY_LEN], uint16_t node,
                               const uint8_t nonce_n[RG_JOIN_NONCE_LEN], const uint8_t uid[RG_UID_LEN],
                               uint16_t fw_version, uint8_t out[RG_FRAME_LEN])
{
    rg_header_t h = make_header(RG_CLASS_JOIN_REQ, node, RG_ADDR_GATEWAY, 0, 0);
    uint8_t aad[RG_AAD_LEN + RG_JOIN_NONCE_LEN], nonce[RG_NONCE_LEN], pt[16] = {0};

    rg_header_pack(&h, out);
    memcpy(&out[RG_HDR_LEN], nonce_n, RG_JOIN_NONCE_LEN);
    memcpy(aad, out, RG_AAD_LEN);
    memcpy(&aad[RG_AAD_LEN], nonce_n, RG_JOIN_NONCE_LEN);
    join_nonce(&h, nonce_n, nonce);

    memcpy(pt, uid, RG_UID_LEN);
    put16(&pt[12], fw_version);
    int rc = rg_ccm_seal(k_node, nonce, aad, sizeof(aad), pt, sizeof(pt), &out[RG_HDR_LEN + RG_JOIN_NONCE_LEN]);
    rg_wipe(pt, sizeof(pt));
    return rc == RG_CRYPTO_OK ? RG_OK : RG_E_CRYPTO;
}

rg_err_t rg_join_open_accept(const uint8_t k_node[RG_KEY_LEN], uint16_t node,
                             const uint8_t nonce_n[RG_JOIN_NONCE_LEN], const uint8_t frame[RG_FRAME_LEN],
                             rg_join_accept_t *out)
{
    rg_header_t h;
    uint8_t aad[RG_AAD_LEN + RG_JOIN_NONCE_LEN], nonce[RG_NONCE_LEN], pt[16];
    rg_err_t e = rg_frame_check(frame, RG_FRAME_LEN, &h);

    if (e != RG_OK) {
        return e;
    }
    if (h.fclass != RG_CLASS_JOIN_ACK) {
        return RG_E_CLASS;
    }
    if (h.src != RG_ADDR_GATEWAY || h.dst != node) {
        return RG_E_ROUTE;
    }
    const uint8_t *nonce_g = &frame[RG_HDR_LEN];
    memcpy(aad, frame, RG_AAD_LEN);
    memcpy(&aad[RG_AAD_LEN], nonce_g, RG_JOIN_NONCE_LEN);
    join_nonce(&h, nonce_g, nonce);

    int rc = rg_ccm_open(k_node, nonce, aad, sizeof(aad), &frame[RG_HDR_LEN + RG_JOIN_NONCE_LEN], 16 + RG_MIC_LEN, pt);
    if (rc != RG_CRYPTO_OK) {
        return rc == RG_CRYPTO_AUTH ? RG_E_AUTH : RG_E_CRYPTO;
    }
    /* echo nonce_n wiąże odpowiedź z naszym żądaniem; dopełnienie musi być zerowe.
     * Treść: nonce_n 8 | T_poll 2 | flagi 1 | t_net 4 | 00 */
    if (!rg_ct_equal(pt, nonce_n, RG_JOIN_NONCE_LEN) || !all_zero(&pt[15], 1)) {
        rg_wipe(pt, sizeof(pt));
        return RG_E_AUTH;
    }
    memcpy(out->nonce_g, nonce_g, RG_JOIN_NONCE_LEN);
    out->poll_interval_s = get16(&pt[8]);
    out->flags = pt[10];
    out->t_net = get32(&pt[11]);
    rg_wipe(pt, sizeof(pt));
    return RG_OK;
}

rg_err_t rg_derive_session(const uint8_t k_node[RG_KEY_LEN], uint16_t node,
                           const uint8_t nonce_n[RG_JOIN_NONCE_LEN], const uint8_t nonce_g[RG_JOIN_NONCE_LEN],
                           uint8_t k_s[RG_KEY_LEN], uint8_t *sid)
{
    uint8_t msg[RG_KDF_LABEL_LEN + 2 + 2 * RG_JOIN_NONCE_LEN], mac[32];

    memcpy(msg, RG_KDF_LABEL, RG_KDF_LABEL_LEN);
    put16(&msg[RG_KDF_LABEL_LEN], node);
    memcpy(&msg[RG_KDF_LABEL_LEN + 2], nonce_n, RG_JOIN_NONCE_LEN);
    memcpy(&msg[RG_KDF_LABEL_LEN + 2 + RG_JOIN_NONCE_LEN], nonce_g, RG_JOIN_NONCE_LEN);
    if (rg_hmac_sha256(k_node, RG_KEY_LEN, msg, sizeof(msg), mac) != RG_CRYPTO_OK) {
        return RG_E_CRYPTO;
    }
    memcpy(k_s, mac, RG_KEY_LEN);
    *sid = mac[RG_KEY_LEN];
    rg_wipe(mac, sizeof(mac));
    return RG_OK;
}

/* ------------------------------------------------------------------ wiadomości */

rg_err_t rg_msg_encode(const rg_msg_t *m, uint8_t out[RG_PAYLOAD_LEN])
{
    uint8_t *b = &out[6];

    memset(out, 0, RG_PAYLOAD_LEN);
    out[0] = m->type;
    out[1] = m->flags;
    put32(&out[2], m->t_ms);

    switch (m->type) {
    case RG_MSG_EVENT: {
        const rg_event_t *e = &m->u.event;
        if (e->count < 1 || e->count > RG_EVENT_MAX_PULSES) {
            return RG_E_MESSAGE;
        }
        put16(&b[0], e->event_id);
        b[2] = e->count;
        put32(&b[3], (uint32_t)e->t_first_ms);
        for (uint8_t i = 0; i + 1 < e->count; i++) {
            put16(&b[7 + 2 * i], e->deltas_ms[i]);
        }
        break;
    }
    case RG_MSG_TAMPER:
        put16(&b[0], m->u.tamper.event_id);
        b[2] = m->u.tamper.opened ? 1 : 0;
        put32(&b[3], (uint32_t)m->u.tamper.t_change_ms);
        break;
    case RG_MSG_STATUS: {
        const rg_status_t *s = &m->u.status;
        put32(&b[0], s->poll_fcnt);
        put32(&b[4], s->pulse_total);
        put16(&b[8], s->last_event_id);
        b[10] = s->pending;
        b[11] = (uint8_t)s->rssi_poll;
        b[12] = (uint8_t)s->noise_floor;
        put32(&b[13], s->uptime_s);
        break;
    }
    case RG_MSG_ACK:
        put32(&b[0], m->u.ack.acked_fcnt);
        put16(&b[4], m->u.ack.event_id);
        break;
    case RG_MSG_POLL:
        break;
    case RG_MSG_CMD:
        b[0] = m->u.cmd.cmd;
        b[1] = m->u.cmd.arg;
        break;
    default:
        return RG_E_MESSAGE;
    }
    return RG_OK;
}

rg_err_t rg_msg_decode(const uint8_t in[RG_PAYLOAD_LEN], rg_msg_t *m)
{
    const uint8_t *b = &in[6];
    uint32_t used;

    memset(m, 0, sizeof(*m));
    m->type = in[0];
    m->flags = in[1];
    m->t_ms = get32(&in[2]);

    switch (m->type) {
    case RG_MSG_EVENT: {
        rg_event_t *e = &m->u.event;
        e->event_id = get16(&b[0]);
        e->count = b[2];
        e->t_first_ms = (int32_t)get32(&b[3]);
        if (e->count < 1 || e->count > RG_EVENT_MAX_PULSES) {
            return RG_E_MESSAGE;
        }
        for (uint8_t i = 0; i + 1 < e->count; i++) {
            e->deltas_ms[i] = get16(&b[7 + 2 * i]);
        }
        used = 7u + 2u * (e->count - 1u);
        break;
    }
    case RG_MSG_TAMPER:
        m->u.tamper.event_id = get16(&b[0]);
        m->u.tamper.opened = b[2];
        m->u.tamper.t_change_ms = (int32_t)get32(&b[3]);
        if (b[2] > 1) {
            return RG_E_MESSAGE;
        }
        used = 7;
        break;
    case RG_MSG_STATUS: {
        rg_status_t *s = &m->u.status;
        s->poll_fcnt = get32(&b[0]);
        s->pulse_total = get32(&b[4]);
        s->last_event_id = get16(&b[8]);
        s->pending = b[10];
        s->rssi_poll = (int8_t)b[11];
        s->noise_floor = (int8_t)b[12];
        s->uptime_s = get32(&b[13]);
        used = 17;
        break;
    }
    case RG_MSG_ACK:
        m->u.ack.acked_fcnt = get32(&b[0]);
        m->u.ack.event_id = get16(&b[4]);
        used = 6;
        break;
    case RG_MSG_POLL:
        used = 0;
        break;
    case RG_MSG_CMD:
        m->u.cmd.cmd = b[0];
        m->u.cmd.arg = b[1];
        if (b[0] < RG_CMD_ARM || b[0] > RG_CMD_REKEY) {
            return RG_E_MESSAGE;
        }
        used = 2;
        break;
    default:
        return RG_E_MESSAGE;
    }
    return all_zero(&b[used], RG_BODY_LEN - used) ? RG_OK : RG_E_MESSAGE;
}

/* ------------------------------------------------------------------ sesja */

void rg_session_start(rg_session_t *s, const uint8_t key[RG_KEY_LEN], uint8_t sid,
                      uint16_t local, uint16_t peer, uint32_t now_ms)
{
    memset(s, 0, sizeof(*s));
    memcpy(s->key, key, RG_KEY_LEN);
    s->sid = sid;
    s->local = local;
    s->peer = peer;
    s->started_ms = now_ms;
    s->active = true;
}

void rg_session_clear(rg_session_t *s)
{
    rg_wipe(s, sizeof(*s));
}

uint32_t rg_session_elapsed(const rg_session_t *s, uint32_t now_ms)
{
    return now_ms - s->started_ms;
}

rg_err_t rg_session_seal(rg_session_t *s, rg_msg_t *m, uint32_t now_ms, uint8_t out[RG_FRAME_LEN])
{
    uint8_t pt[RG_PAYLOAD_LEN], nonce[RG_NONCE_LEN];
    rg_header_t h;
    rg_err_t e;

    s->tx_fcnt++;
    h = make_header(RG_CLASS_DATA, s->local, s->peer, s->tx_fcnt, s->sid);
    m->t_ms = rg_session_elapsed(s, now_ms);
    if ((e = rg_msg_encode(m, pt)) != RG_OK) {
        return e;
    }
    rg_header_pack(&h, out);
    data_nonce(&h, nonce);
    int rc = rg_ccm_seal(s->key, nonce, out, RG_AAD_LEN, pt, RG_PAYLOAD_LEN, &out[RG_HDR_LEN]);
    rg_wipe(pt, sizeof(pt));
    return rc == RG_CRYPTO_OK ? RG_OK : RG_E_CRYPTO;
}

rg_err_t rg_session_open(rg_session_t *s, const uint8_t frame[RG_FRAME_LEN], uint32_t now_ms,
                         rg_header_t *h, rg_msg_t *m)
{
    uint8_t pt[RG_PAYLOAD_LEN], nonce[RG_NONCE_LEN];
    rg_err_t e = rg_frame_check(frame, RG_FRAME_LEN, h);

    if (e != RG_OK) {
        return e;
    }
    if (h->fclass != RG_CLASS_DATA) {
        return RG_E_CLASS;
    }
    if (h->src != s->peer || h->dst != s->local) {
        return RG_E_ROUTE;
    }
    if (!s->active || h->sid != s->sid) {
        return RG_E_SESSION;
    }
    if (h->fcnt <= s->rx_fcnt) {
        return RG_E_REPLAY;
    }

    data_nonce(h, nonce);
    int rc = rg_ccm_open(s->key, nonce, frame, RG_AAD_LEN, &frame[RG_HDR_LEN], RG_PAYLOAD_LEN + RG_MIC_LEN, pt);
    if (rc != RG_CRYPTO_OK) {
        return rc == RG_CRYPTO_AUTH ? RG_E_AUTH : RG_E_CRYPTO;
    }
    e = rg_msg_decode(pt, m);
    rg_wipe(pt, sizeof(pt));
    if (e != RG_OK) {
        return e;
    }

    int32_t skew = (int32_t)(m->t_ms - rg_session_elapsed(s, now_ms));
    int32_t dev = skew - s->offset_ms;
    if (dev > RG_TIME_WINDOW_MS || dev < -RG_TIME_WINDOW_MS) {
        return RG_E_STALE;
    }

    s->rx_fcnt = h->fcnt;
    s->offset_ms += dev / 8;            /* powolne śledzenie dryfu zegara */
    s->rx_count++;
    return RG_OK;
}

/* ------------------------------------------------------------------ skakanie po kanałach */

uint8_t rg_hop_channel(const uint8_t k_hop[RG_KEY_LEN], uint32_t slot)
{
    uint8_t in[16] = { 0 }, out[16];
    memcpy(in, RG_HOP_LABEL, RG_HOP_LABEL_LEN);
    put32(&in[RG_HOP_LABEL_LEN], slot);
    if (rg_aes128_encrypt_block(k_hop, in, out) != RG_CRYPTO_OK) {
        return RG_HOP_NONE;
    }
    return (uint8_t)(get32(out) % RG_HOP_CHANNELS);
}

uint32_t rg_hop_tx_delay_ms(uint32_t t_net, uint32_t reply_ms)
{
    uint32_t ph = t_net % RG_HOP_SLOT_MS;
    uint32_t lo = RG_HOP_GUARD_MS, hi = RG_HOP_SLOT_MS - RG_HOP_GUARD_MS - reply_ms;
    if (ph < lo) {
        return lo - ph;
    }
    if (ph >= hi) {
        return RG_HOP_SLOT_MS - ph + lo;
    }
    return 0;
}

void rg_netclock_start(rg_netclock_t *c, uint32_t t_net0, uint32_t local_ms)
{
    c->active = true;
    c->t_net0 = t_net0;
    c->a_net = t_net0;
    c->a_local = local_ms;
    c->rate_ppm = 0;
}

uint32_t rg_netclock_now(const rg_netclock_t *c, uint32_t local_ms)
{
    int32_t dt = (int32_t)(local_ms - c->a_local);
    int32_t adj = (int32_t)((int64_t)dt * c->rate_ppm / 1000000);   /* dzielenie z obcięciem do zera */
    return c->a_net + (uint32_t)dt + (uint32_t)adj;
}

static int32_t clamp32(int32_t v, int32_t lim)
{
    return v > lim ? lim : v < -lim ? -lim : v;
}

int32_t rg_netclock_update(rg_netclock_t *c, uint32_t local_ms, uint32_t gw_t_ms, uint32_t airtime_ms)
{
    uint32_t pred = rg_netclock_now(c, local_ms);
    uint32_t measured = c->t_net0 + gw_t_ms + airtime_ms;
    int32_t step = clamp32((int32_t)(measured - pred), RG_HOP_MAX_CORR_MS);
    int32_t dt = (int32_t)(local_ms - c->a_local);

    if (dt >= RG_HOP_SLOT_MS && step <= RG_HOP_GUARD_MS && step >= -RG_HOP_GUARD_MS) {
        int32_t rate = c->rate_ppm + (int32_t)((int64_t)step * 1000000 / (2 * (int64_t)dt));
        c->rate_ppm = clamp32(rate, RG_HOP_MAX_DRIFT_PPM);
    }
    c->a_net = pred + (uint32_t)step;
    c->a_local = local_ms;
    return step;
}
