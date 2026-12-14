/*
 * Roller Guard: linkowy czujnik otwarcia rolety (węzeł radiowy).
 *
 * Protokół: docs/02-protokol.md. Tożsamość i klucz węzła: secrets/nodes/node_XXXX.h
 * (tools/provision_node.py), wybór przy konfiguracji CMake: -DRG_NODE=0001.
 *
 * Stany:
 *   JOINING  co pewien czas seria JOIN_REQ (świeży nonce_n) na wszystkich kanałach, czeka na JOIN_ACK
 *            na kanale spotkań
 *   RUNNING  sesja: odpowiedzi na POLL, zdarzenia z ponowieniami, komendy, nadzór łącza; przy fladze
 *            RG_GF_HOP kanał zmienia się co slot czasu sieci (docs/02-protokol.md, rozdz. 8.5)
 *
 * Wszystko działa w pętli głównej; przerwania radia tylko buforują ramki (modules/rg_radio.c).
 */
#include <string.h>
#include "main.h"
#include "app.h"
#include "console.h"
#include "rg_crypto.h"
#include "rg_proto.h"
#include "rg_radio.h"
#include "rg_selftest.h"
#include "sensor.h"
#include "ui.h"

#ifndef RG_NODE_CONFIG
#error "Brak konfiguracji węzła: tools/provision_node.py --addr N, potem cmake -DRG_NODE=000N"
#endif
#include RG_NODE_CONFIG                 /* RG_NODE_ADDR, RG_NODE_KEY, RG_HOP_KEY */
#ifndef RG_HAVE_HOP_KEY
#error "Nagłówek węzła bez klucza sieci K_hop: uruchom ponownie tools/provision_node.py --addr N (dopisze go)"
#endif

#define FW_VERSION              0x0100u

#define JOIN_BACKOFF_MIN_MS     2000u   /* >= RG_JOIN_MIN_INTERVAL_MS bramki */
#define JOIN_BACKOFF_MAX_MS     30000u
#define JOIN_JITTER_MS          1000u
#define CONFIRM_TRIES           3u      /* STATUS otwierający sesję, aż bramka odpowie w nowej sesji */
#define CONFIRM_RETRY_MS        1500u
#define RETRY_MIN_MS            100u
#define RETRY_MAX_MS            500u
#define EVQ_LEN                 8u
#define JAM_FLAG_HOLD_MS        60000u  /* JAMMED trzyma się minutę od ostatniego wykrycia */
#define IDENTIFY_DEFAULT_S      10u
#define REJECT_LOG_GAP_MS       200u    /* ogranicza log przy zalewie ramek */

typedef enum { ST_JOINING, ST_RUNNING } state_t;

/* Niepotwierdzone zdarzenie (EVENT albo TAMPER). Czasy w HAL_GetTick(); na czas sesji przelicza
 * je dopiero nadawanie, więc zdarzenie sprzed bieżącej sesji ma ujemny czas (spec. 6.3). */
typedef struct {
    uint8_t  type;
    uint16_t event_id;
    uint8_t  count;                         /* EVENT: liczba impulsów; TAMPER: 1 */
    uint8_t  opened;                        /* TAMPER */
    uint32_t t[RG_EVENT_MAX_PULSES];
    uint8_t  tries;                         /* nadania spontaniczne */
    uint32_t next_try_ms;
} pending_t;

static struct {
    state_t      state;
    rg_session_t s;
    uint16_t     poll_interval_s;
    uint32_t     last_rx_ms;                /* ostatnia przyjęta ramka od bramki */
    bool         confirmed;                 /* bramka odpowiedziała w tej sesji */
    uint8_t      confirm_tries;
    uint32_t     confirm_next_ms;
    uint32_t     sessions;

    uint8_t      nonce_n[RG_JOIN_NONCE_LEN];
    uint8_t      join_frame[RG_FRAME_LEN];
    uint8_t      burst_left;                /* kopie serii JOIN_REQ do nadania */
    uint32_t     burst_next_ms;
    bool         join_outstanding;
    uint32_t     join_next_ms;
    uint8_t      join_attempt;

    bool         armed, local_alarm, tamper_open;
    uint32_t     jam_until_ms;
    bool         jammed;
    int8_t       rssi_poll;

    pending_t    q[EVQ_LEN];
    uint8_t      q_head, q_count;
    uint16_t     next_event_id, last_event_id;
    uint32_t     events_dropped;

    uint32_t     pulse_total;
    uint32_t     gather[RG_EVENT_MAX_PULSES];
    uint8_t      gather_n;
    uint32_t     recent[RG_PULSE_ALARM_COUNT];  /* ostatnie impulsy dla lokalnej logiki */
    uint8_t      recent_n;

    rg_netclock_t net;                      /* zegar sieci; aktywny = skakanie po kanałach */
    uint32_t     hop_slot;
    uint8_t      hop_ch;
    int32_t      hop_last_corr;

    uint32_t     rejected[RG_E_CRYPTO + 1];
    uint32_t     last_reject_log_ms;
} n;

/* ------------------------------------------------------------------ pomocnicze */

static uint32_t rand_range(uint32_t lo, uint32_t hi)
{
    return lo + rg_random_u32() % (hi - lo + 1u);
}

static bool time_reached(uint32_t now, uint32_t t)
{
    return (int32_t)(now - t) >= 0;
}

static uint8_t node_flags(void)
{
    uint8_t f = 0;
    f |= n.armed ? RG_NF_ARMED : 0;
    f |= n.local_alarm ? RG_NF_LOCAL_ALARM : 0;
    f |= n.tamper_open ? RG_NF_TAMPER : 0;
    f |= n.jammed ? RG_NF_JAMMED : 0;
    f |= n.q_count ? RG_NF_PENDING : 0;
    return f;
}

static void set_armed(bool armed, const char *why)
{
    if (armed != n.armed) {
        LOG("%s (%s)", armed ? "UZBROJONY" : "rozbrojony", why);
    }
    n.armed = armed;
    if (!armed) {
        n.local_alarm = false;              /* alarm lokalny trzyma się do rozbrojenia */
    }
    ui_set_armed(n.armed);
    ui_set_alarm(n.local_alarm);
}

static void log_reject(rg_err_t e, const rg_header_t *h, int16_t rssi, uint32_t now)
{
    n.rejected[e]++;
    if (now - n.last_reject_log_ms >= REJECT_LOG_GAP_MS) {
        n.last_reject_log_ms = now;
        LOG("odrzucona ramka: %s (src 0x%04X fcnt %lu rssi %d)", rg_err_str(e), h->src,
            (unsigned long)h->fcnt, rssi);
    }
}

/* ------------------------------------------------------------------ kanały (rozdz. 8.5) */

static uint32_t frame_airtime_ms(void)
{
    return (rg_radio_airtime_us(RG_FRAME_LEN) + 500u) / 1000u;
}

/* Strojenie na kanał bieżącego slotu (bez skakania: kanał spotkań). AES liczony raz na slot. */
static void hop_tick(uint32_t now)
{
    if (!n.net.active) {
        rg_radio_tune(RG_HOP_RENDEZVOUS);
        return;
    }
    uint32_t slot = rg_netclock_now(&n.net, now) / RG_HOP_SLOT_MS;
    if (slot != n.hop_slot || n.hop_ch == RG_HOP_NONE) {
        n.hop_slot = slot;
        n.hop_ch = rg_hop_channel(RG_HOP_KEY, slot);
        if (n.hop_ch == RG_HOP_NONE) {
            n.hop_ch = RG_HOP_RENDEZVOUS;   /* błąd AES: zostajemy na kanale spotkań, nadzór zrobi resztę */
        }
    }
    rg_radio_tune(n.hop_ch);
}

/* Nadawanie tylko w oknie slotu [GUARD, SLOT - GUARD): przy granicy slotu bramka może już słuchać
 * na innym kanale. Bez skakania zawsze otwarte. */
static bool tx_window_open(uint32_t now)
{
    return !n.net.active || rg_hop_tx_delay_ms(rg_netclock_now(&n.net, now), 0) == 0;
}

/* ------------------------------------------------------------------ kolejka zdarzeń */

static pending_t *q_at(uint8_t i) { return &n.q[(n.q_head + i) % EVQ_LEN]; }

static void q_pop(void)
{
    n.q_head = (uint8_t)((n.q_head + 1) % EVQ_LEN);
    n.q_count--;
}

static pending_t *q_push(uint8_t type)
{
    if (n.q_count == EVQ_LEN) {
        LOG("bufor zdarzeń pełny: porzucam event_id %u", q_at(0)->event_id);
        q_pop();
        n.events_dropped++;
    }
    pending_t *p = q_at(n.q_count);
    n.q_count++;
    memset(p, 0, sizeof(*p));
    p->type = type;
    if (++n.next_event_id == 0) {
        n.next_event_id = 1;                /* 0 znaczy "brak zdarzenia" */
    }
    p->event_id = n.next_event_id;
    n.last_event_id = p->event_id;
    p->next_try_ms = HAL_GetTick();
    /* Nowe zdarzenie wznawia nadawanie spontaniczne także zaległego (np. po końcu zagłuszania). */
    q_at(0)->tries = 0;
    q_at(0)->next_try_ms = HAL_GetTick();
    return p;
}

static void build_pending_msg(const pending_t *p, rg_msg_t *m)
{
    memset(m, 0, sizeof(*m));
    m->type = p->type;
    if (p->type == RG_MSG_EVENT) {
        m->u.event.event_id = p->event_id;
        m->u.event.count = p->count;
        m->u.event.t_first_ms = (int32_t)(p->t[0] - n.s.started_ms);
        for (uint8_t i = 0; i + 1 < p->count; i++) {
            uint32_t d = p->t[i + 1] - p->t[i];
            m->u.event.deltas_ms[i] = (uint16_t)(d > 0xFFFF ? 0xFFFF : d);
        }
    } else {
        m->u.tamper.event_id = p->event_id;
        m->u.tamper.opened = p->opened;
        m->u.tamper.t_change_ms = (int32_t)(p->t[0] - n.s.started_ms);
    }
}

/* ------------------------------------------------------------------ nadawanie w sesji */

static bool send_msg(rg_msg_t *m, uint8_t extra_flags)
{
    uint8_t frame[RG_FRAME_LEN];
    uint32_t now = HAL_GetTick();

    if (!tx_window_open(now)) {
        return false;                       /* granica slotu: wywołujący spróbuje później */
    }
    hop_tick(now);
    m->flags = node_flags() | extra_flags;
    if (rg_session_seal(&n.s, m, now, frame) != RG_OK) {
        LOG("błąd szyfrowania ramki");
        return false;
    }
    ui_tx_flash(now);
    if (!rg_radio_send(frame, RG_FRAME_LEN)) {
        LOG("nadawanie nieudane (limit 1%% albo radio)");
        return false;
    }
    return true;
}

static void send_status(uint32_t poll_fcnt, uint8_t extra_flags)
{
    rg_msg_t m = { .type = RG_MSG_STATUS };
    m.u.status = (rg_status_t){
        .poll_fcnt = poll_fcnt,
        .pulse_total = n.pulse_total,
        .last_event_id = n.last_event_id,
        .pending = n.q_count,
        .rssi_poll = n.rssi_poll,
        .noise_floor = rg_radio_noise_floor(),
        .uptime_s = HAL_GetTick() / 1000u,
    };
    send_msg(&m, extra_flags);
}

static void send_pending(pending_t *p, uint8_t extra_flags, const char *why)
{
    rg_msg_t m;
    build_pending_msg(p, &m);
    if (send_msg(&m, extra_flags)) {
        LOG("-> %s event_id %u (%s, fcnt %lu)", p->type == RG_MSG_EVENT ? "EVENT" : "TAMPER",
            p->event_id, why, (unsigned long)n.s.tx_fcnt);
    }
}

static void send_ack(uint32_t fcnt)
{
    rg_msg_t m = { .type = RG_MSG_ACK };
    m.u.ack.acked_fcnt = fcnt;
    send_msg(&m, 0);
}

/* ------------------------------------------------------------------ JOIN */

static void enter_joining(const char *why)
{
    LOG("JOIN: %s", why);
    rg_session_clear(&n.s);
    n.net.active = false;                   /* JOIN zawsze od kanału spotkań */
    n.burst_left = 0;
    n.state = ST_JOINING;
    n.join_attempt = 0;
    n.join_outstanding = false;
    n.join_next_ms = HAL_GetTick() + rand_range(0, JOIN_JITTER_MS);
    ui_set_link(UI_LINK_JOINING);
}

/* Kanał i-tej kopii serii JOIN_REQ: wszystkie kanały po kolei, kanał spotkań na końcu
 * (tam węzeł czeka na JOIN_ACK). Tak samo gateway/proto/hop.py, join_burst(). */
static uint8_t burst_channel(uint8_t i)
{
    if (i == RG_HOP_CHANNELS - 1u) {
        return RG_HOP_RENDEZVOUS;
    }
    return i < RG_HOP_RENDEZVOUS ? i : (uint8_t)(i + 1u);
}

static void joining_tick(uint32_t now)
{
    /* Seria: kopie co RG_HOP_BURST_STEP_MS, nadawane z pętli głównej (czujnik dalej próbkowany).
     * Bramka słucha na kanale bieżącego slotu, którego węzeł przed JOIN nie zna. */
    if (n.burst_left) {
        if (time_reached(now, n.burst_next_ms)) {
            rg_radio_send_on(burst_channel((uint8_t)(RG_HOP_CHANNELS - n.burst_left)), n.join_frame, RG_FRAME_LEN);
            n.burst_left--;
            n.burst_next_ms += RG_HOP_BURST_STEP_MS;
        }
        return;
    }
    if (!time_reached(now, n.join_next_ms)) {
        return;
    }
    uint8_t uid[RG_UID_LEN];

    rg_random(n.nonce_n, sizeof(n.nonce_n));         /* świeży nonce przy każdej próbie */
    rg_uid(uid);
    if (rg_join_build_request(RG_NODE_KEY, RG_NODE_ADDR, n.nonce_n, uid, FW_VERSION, n.join_frame) == RG_OK) {
        ui_tx_flash(now);
        n.burst_left = RG_HOP_CHANNELS;
        n.burst_next_ms = now;
        n.join_outstanding = true;
        LOG("-> JOIN_REQ (próba %u, seria %u kanałów)", n.join_attempt + 1, RG_HOP_CHANNELS);
    }

    uint32_t backoff = JOIN_BACKOFF_MIN_MS << (n.join_attempt < 4 ? n.join_attempt : 4);
    if (backoff > JOIN_BACKOFF_MAX_MS) {
        backoff = JOIN_BACKOFF_MAX_MS;
    }
    n.join_next_ms = now + backoff + rand_range(0, JOIN_JITTER_MS);
    if (n.join_attempt < 255) {
        n.join_attempt++;
    }
    ui_set_link(n.join_attempt > 3 ? UI_LINK_LOST : UI_LINK_JOINING);
}

static void joining_rx(const rg_rx_frame_t *f)
{
    rg_header_t h;
    rg_join_accept_t acc;
    uint8_t k_s[RG_KEY_LEN], sid;

    if (rg_frame_check(f->data, f->len, &h) != RG_OK || h.fclass != RG_CLASS_JOIN_ACK || h.dst != RG_NODE_ADDR) {
        return;                             /* w trakcie JOIN interesuje nas tylko JOIN_ACK do nas */
    }
    if (!n.join_outstanding) {
        return;
    }
    rg_err_t e = rg_join_open_accept(RG_NODE_KEY, RG_NODE_ADDR, n.nonce_n, f->data, &acc);
    if (e != RG_OK) {
        log_reject(e, &h, f->rssi, f->t_ms);
        return;
    }
    if (rg_derive_session(RG_NODE_KEY, RG_NODE_ADDR, n.nonce_n, acc.nonce_g, k_s, &sid) != RG_OK) {
        return;
    }
    n.join_outstanding = false;             /* nonce_n zużyty: kopia JOIN_ACK nic już nie zmieni */
    rg_session_start(&n.s, k_s, sid, RG_NODE_ADDR, RG_ADDR_GATEWAY, f->t_ms);
    rg_wipe(k_s, sizeof(k_s));
    n.net.active = false;
    if (acc.flags & RG_GF_HOP) {
        rg_netclock_start(&n.net, acc.t_net, f->t_ms);  /* t_net = czas sieci na końcu JOIN_ACK */
        n.hop_ch = RG_HOP_NONE;
    }

    n.state = ST_RUNNING;
    n.sessions++;
    n.poll_interval_s = acc.poll_interval_s ? acc.poll_interval_s : RG_POLL_INTERVAL_S;
    n.last_rx_ms = f->t_ms;
    n.confirmed = false;
    n.confirm_tries = 0;
    n.confirm_next_ms = HAL_GetTick();
    set_armed(acc.flags & RG_GF_ARMED, "JOIN_ACK");
    ui_set_link(UI_LINK_UP);
    LOG("<- JOIN_ACK: sesja sid 0x%02X, T_poll %u s, rssi %d, skakanie %s", sid, n.poll_interval_s, f->rssi,
        n.net.active ? "TAK" : "nie");
}

/* ------------------------------------------------------------------ praca w sesji */

static void handle_cmd(const rg_header_t *h, const rg_cmd_t *c, uint32_t now)
{
    send_ack(h->fcnt);
    switch (c->cmd) {
    case RG_CMD_ARM:
        set_armed(true, "komenda ARM");
        break;
    case RG_CMD_DISARM:
        set_armed(false, "komenda DISARM");
        break;
    case RG_CMD_IDENTIFY:
        LOG("<- IDENTIFY %u s", c->arg ? c->arg : IDENTIFY_DEFAULT_S);
        ui_identify(now, c->arg ? c->arg : IDENTIFY_DEFAULT_S);
        break;
    case RG_CMD_REKEY:
        enter_joining("komenda REKEY");
        break;
    default:
        break;
    }
}

static void running_rx(const rg_rx_frame_t *f)
{
    rg_header_t h;
    rg_msg_t m;

    rg_err_t e = rg_session_open(&n.s, f->data, f->t_ms, &h, &m);
    if (e == RG_E_ROUTE || e == RG_E_CLASS) {
        return;                             /* ruch do innych węzłów, JOIN innych węzłów */
    }
    if (e != RG_OK) {
        log_reject(e, &h, f->rssi, f->t_ms);
        return;
    }

    n.last_rx_ms = f->t_ms;
    n.confirmed = true;
    if (n.net.active) {
        n.hop_last_corr = rg_netclock_update(&n.net, f->t_ms, m.t_ms, frame_airtime_ms());
    }
    if (m.type != RG_MSG_CMD) {
        set_armed(m.flags & RG_GF_ARMED, "flaga bramki");
    }

    switch (m.type) {
    case RG_MSG_POLL:
        n.rssi_poll = (int8_t)(f->rssi < -128 ? -128 : f->rssi);
        if (n.q_count) {
            send_pending(q_at(0), RG_NF_RESPONSE, "odpowiedź na POLL");
        } else {
            send_status(h.fcnt, RG_NF_RESPONSE);
            LOG("<- POLL fcnt %lu (rssi %d, kanał %u, faza %lu ms, korekta %ld ms) -> STATUS", (unsigned long)h.fcnt,
                f->rssi, rg_radio_channel(), (unsigned long)(rg_netclock_now(&n.net, f->t_ms) % RG_HOP_SLOT_MS),
                (long)n.hop_last_corr);
        }
        break;
    case RG_MSG_ACK:
        if (n.q_count && m.u.ack.event_id == q_at(0)->event_id) {
            LOG("<- ACK event_id %u", m.u.ack.event_id);
            q_pop();
            if (n.q_count) {
                q_at(0)->next_try_ms = HAL_GetTick();   /* następne zaległe od razu */
            }
        }
        break;
    case RG_MSG_CMD:
        handle_cmd(&h, &m.u.cmd, f->t_ms);
        break;
    default:
        break;                              /* EVENT/STATUS/TAMPER płyną tylko od węzła */
    }
}

static void running_tick(uint32_t now)
{
    /* Nadzór: brak przyjętej ramki od bramki przez RG_SUPERVISION_MISSES okresów odpytywania. */
    int32_t supervision_ms = (int32_t)RG_SUPERVISION_MISSES * n.poll_interval_s * 1000 + 1000;
    if ((int32_t)(now - n.last_rx_ms) > supervision_ms) {     /* ze znakiem: odporne na last_rx_ms > now */
        enter_joining(n.jammed ? "utrata nadzoru, kanał zagłuszany" : "utrata nadzoru (brak POLL)");
        return;
    }
    if (rg_session_elapsed(&n.s, now) > RG_SESSION_MAX_AGE_S * 1000u || n.s.tx_fcnt > 0xFFFFFF00u) {
        enter_joining("odnowienie klucza sesji (wiek)");
        return;
    }

    if (!tx_window_open(now)) {
        return;                             /* nadania spontaniczne poczekają na okno slotu */
    }

    /* STATUS otwierający sesję (spec. 5.5 pkt 6), ponawiany aż bramka odpowie w nowej sesji. */
    if (!n.confirmed && n.confirm_tries < CONFIRM_TRIES && time_reached(now, n.confirm_next_ms)) {
        n.confirm_tries++;
        n.confirm_next_ms = now + CONFIRM_RETRY_MS + rand_range(0, 500);
        send_status(0, 0);
        LOG("-> STATUS otwierający sesję (%u/%u)", n.confirm_tries, CONFIRM_TRIES);
        return;
    }
    if (n.confirm_tries == 0) {
        return;
    }

    /* Spontaniczne nadanie najstarszego zaległego zdarzenia z ponowieniami. */
    if (n.q_count) {
        pending_t *p = q_at(0);
        if (p->tries <= RG_MAX_RETRIES && time_reached(now, p->next_try_ms)) {
            p->tries++;
            p->next_try_ms = now + RG_ACK_TIMEOUT_MS + rand_range(RETRY_MIN_MS, RETRY_MAX_MS);
            send_pending(p, 0, p->tries == 1 ? "nowe" : "ponowienie");
            if (p->tries > RG_MAX_RETRIES) {
                LOG("brak ACK po %u próbach: event_id %u czeka na POLL", p->tries, p->event_id);
            }
        }
    }
}

/* ------------------------------------------------------------------ czujnik */

static void on_pulse(uint32_t t)
{
    n.pulse_total++;

    /* Lokalna logika: RG_PULSE_ALARM_COUNT impulsów w RG_PULSE_WINDOW_MS przy uzbrojeniu. */
    if (n.recent_n == RG_PULSE_ALARM_COUNT) {
        memmove(n.recent, n.recent + 1, sizeof(n.recent[0]) * (RG_PULSE_ALARM_COUNT - 1));
        n.recent_n--;
    }
    n.recent[n.recent_n++] = t;
    if (n.armed && !n.local_alarm && n.recent_n == RG_PULSE_ALARM_COUNT
        && t - n.recent[0] <= RG_PULSE_WINDOW_MS) {
        n.local_alarm = true;
        ui_set_alarm(true);
        LOG("ALARM LOKALNY: %u impulsy w %lu ms", RG_PULSE_ALARM_COUNT, (unsigned long)(t - n.recent[0]));
    }

    n.gather[n.gather_n++] = t;
}

static void close_gather(void)
{
    pending_t *p = q_push(RG_MSG_EVENT);
    p->count = n.gather_n;
    memcpy(p->t, n.gather, sizeof(n.gather[0]) * n.gather_n);
    LOG("zdarzenie %u: %u impulsów", p->event_id, p->count);
    n.gather_n = 0;
}

static void on_tamper(uint32_t t)
{
    n.tamper_open = !n.tamper_open;
    pending_t *p = q_push(RG_MSG_TAMPER);
    p->count = 1;
    p->opened = n.tamper_open;
    p->t[0] = t;
    LOG("obudowa %s (event_id %u)", n.tamper_open ? "OTWARTA" : "zamknięta", p->event_id);
}

static void print_status(uint32_t now)
{
    const rg_radio_stats_t *r = rg_radio_stats();
    LOG("--- węzeł 0x%04X, fw %04X, uptime %lu s", RG_NODE_ADDR, FW_VERSION, (unsigned long)(now / 1000u));
    if (n.state == ST_RUNNING) {
        LOG("sesja sid 0x%02X (nr %lu), wiek %lu s, fcnt tx %lu rx %lu, offset zegara %ld ms",
            n.s.sid, (unsigned long)n.sessions, (unsigned long)(rg_session_elapsed(&n.s, now) / 1000u),
            (unsigned long)n.s.tx_fcnt, (unsigned long)n.s.rx_fcnt, (long)n.s.offset_ms);
    } else {
        LOG("JOIN w toku, próba %u", n.join_attempt);
    }
    if (n.net.active) {
        uint32_t t = rg_netclock_now(&n.net, now);
        LOG("skakanie: slot %lu, kanał %u (%lu kHz), czas sieci %lu ms, ostatnia korekta %ld ms",
            (unsigned long)(t / RG_HOP_SLOT_MS), rg_radio_channel(),
            (unsigned long)(rg_radio_channel_hz(rg_radio_channel()) / 1000u), (unsigned long)t,
            (long)n.hop_last_corr);
    } else {
        LOG("kanał %lu kHz (bez skakania)", (unsigned long)(rg_radio_channel_hz(rg_radio_channel()) / 1000u));
    }
    LOG("flagi 0x%02X, impulsy %lu, zaległe %u, porzucone %lu, tło %d dBm",
        node_flags(), (unsigned long)n.pulse_total, n.q_count, (unsigned long)n.events_dropped,
        rg_radio_noise_floor());
    LOG("radio: rx %lu, crc %lu, restarty %lu, przepełnienia %lu, tx %lu, timeout %lu, limit 1%% %lu, czas nadawania %lu ms",
        (unsigned long)r->rx_ok, (unsigned long)r->rx_crc_err, (unsigned long)r->rx_restarts,
        (unsigned long)r->rx_overflow,
        (unsigned long)r->tx_ok, (unsigned long)r->tx_timeout, (unsigned long)r->tx_blocked,
        (unsigned long)r->airtime_ms);
    LOG("odrzucone: auth %lu, replay %lu, stale %lu, session %lu, message %lu, inne %lu",
        (unsigned long)n.rejected[RG_E_AUTH], (unsigned long)n.rejected[RG_E_REPLAY],
        (unsigned long)n.rejected[RG_E_STALE], (unsigned long)n.rejected[RG_E_SESSION],
        (unsigned long)n.rejected[RG_E_MESSAGE],
        (unsigned long)(n.rejected[RG_E_LENGTH] + n.rejected[RG_E_FOREIGN] + n.rejected[RG_E_VERSION]
                        + n.rejected[RG_E_TTL]));
}

/* ------------------------------------------------------------------ main */

static void halt(const char *why)
{
    LOG("STOP: %s. Czujnik nie nadaje.", why);
    ui_init();
    while (1) {
        HAL_GPIO_TogglePin(LED1_GPIO_Port, LED1_Pin);
        HAL_GPIO_TogglePin(LED3_GPIO_Port, LED3_Pin);
        HAL_Delay(100);
    }
}

void app_main(void)
{
    uint8_t uid[RG_UID_LEN];
    sensor_events_t ev;
    rg_rx_frame_t f;

    console_init();
    LOG("Roller Guard: czujnik 0x%04X, fw %04X", RG_NODE_ADDR, FW_VERSION);
    ui_init();
    if (rg_crypto_init() != RG_CRYPTO_OK) {
        halt("błąd inicjalizacji AES/HASH/RNG");
    }
    rg_uid(uid);
    console_hex("UID", uid, sizeof(uid));
    if (!rg_selftest_run()) {
        halt("samotest kryptografii/protokołu nieudany");
    }

    sensor_init();
    rg_radio_init();

    memset(&n, 0, sizeof(n));
    n.next_event_id = (uint16_t)rg_random_u32();    /* losowy start: numery nie powtarzają się po restarcie */
    n.poll_interval_s = RG_POLL_INTERVAL_S;
    set_armed(true, "start: domyślnie uzbrojony do czasu JOIN");
    enter_joining("start");

    while (1) {
        uint32_t now = HAL_GetTick();

        sensor_poll(now, &ev);
        if (ev.pressed & (1u << SENSOR_B1)) {
            if (n.gather_n == RG_EVENT_MAX_PULSES) {
                close_gather();
            }
            on_pulse(ev.t_press_ms[SENSOR_B1]);
        }
        if (ev.pressed & (1u << SENSOR_B2)) {
            on_tamper(ev.t_press_ms[SENSOR_B2]);
        }
        if (ev.pressed & (1u << SENSOR_B3)) {
            print_status(now);
        }
        if (n.gather_n && (n.gather_n == RG_EVENT_MAX_PULSES || now - n.gather[n.gather_n - 1] >= RG_PULSE_GATHER_MS)) {
            close_gather();
        }

        if (rg_radio_poll_noise(now)) {
            if (!n.jammed) {
                LOG("ZAGŁUSZANIE? kanał zajęty > 1 s, tło %d dBm", rg_radio_noise_floor());
            }
            n.jam_until_ms = now + JAM_FLAG_HOLD_MS;
        }
        bool jammed = !time_reached(now, n.jam_until_ms) && n.jam_until_ms != 0;
        if (n.jammed && !jammed) {
            LOG("kanał wolny od minuty: kasuję JAMMED");
        }
        n.jammed = jammed;

        hop_tick(now);
        while (rg_radio_receive(&f)) {
            if (n.state == ST_JOINING) {
                joining_rx(&f);
            } else {
                running_rx(&f);
            }
        }

        /* Ramka mogła przyjść już po odczycie `now` na początku pętli (f->t_ms > now). Ze starym `now`
         * różnice now - last_rx_ms i wiek sesji przekręcały się przez zero (~49 dni), czyli fałszywa
         * utrata nadzoru albo wygaśnięcie sesji i JOIN od nowa (20 razy w teście 5 h). */
        now = HAL_GetTick();
        if (n.state == ST_JOINING) {
            joining_tick(now);
        } else {
            running_tick(now);
        }
        ui_tick(now);
    }
}
