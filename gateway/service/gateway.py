"""Rdzeń bramki: sesje czujników, odpytywanie, nadzór, zdarzenia, komendy, alarmy.

Specyfikacja: docs/02-protokol.md (rozdz. 5, 7, 8, 9, 10). Jeden wątek: pętla step()
stroi radio na kanał bieżącego slotu (skakanie, rozdz. 8.5), odbiera ramkę (albo mierzy tło RF),
obsługuje komendy z centrali i harmonogram odpytań.
Radio, uplink (MQTT) i zegary są wstrzykiwane, patrz service/__main__.py i tests/test_gateway.py.
"""
import logging
import os
import random
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

from proto import crypto, hop
from proto.cheader import common_header
from proto.constants import (ACK_TIMEOUT_MS, ADDR_GATEWAY, FRAME_LEN, HOP_CHANNELS, HOP_RENDEZVOUS, HOP_REPLY_MS, HOP_SLOT_MS, JOIN_MIN_INTERVAL_MS, MAX_RETRIES,
                             REPLY_DELAY_MS, SESSION_MAX_AGE_S, SUPERVISION_MISSES, Cmd, FrameClass, GwFlag, NodeFlag)
from proto.frame import FrameError, split
from proto.join import build_join_accept, open_join_request
from proto.messages import Ack, Command, Event, MessageError, Poll, Status, Tamper
from proto.session import ReplayError, Session, StaleError

from .noise import NoiseMonitor

log = logging.getLogger("rg.gateway")

AUTH_FAIL_WINDOW_S = 60
AUTH_FAIL_THRESHOLD = 5
ALARM_REPEAT_S = 60             # ten sam alarm (rodzaj, węzeł) najwyżej raz na minutę
CMD_MAX_AGE_S = 30
CMD_FUTURE_TOLERANCE_S = 5
CMD_QUEUE_MAX = 8
NOISE_SAMPLE_S = 0.1
GW_STATUS_PERIOD_S = 30
PENDING_SESSION_TTL_S = 60      # niepotwierdzona sesja (np. z powtórzonego JOIN_REQ) wygasa
EVENT_DEDUP = 64
JOIN_NONCE_MEMORY = 64
JOIN_BURST_COPY_S = 0.5         # ten sam nonce_n w tym czasie = kolejna kopia z serii JOIN_REQ, nie atak

RADIO = common_header("radio_params.h")
FRAME_AIRTIME_S = (RADIO["FSK_PREAMBLE_LENGTH"] + 3 + 1 + FRAME_LEN + 2) * 8 / RADIO["FSK_DATARATE"]

ACTIONS = {"arm": Cmd.ARM, "disarm": Cmd.DISARM, "identify": Cmd.IDENTIFY, "rekey": Cmd.REKEY}
REPEATABLE_ALARMS = {"supervision_lost", "supervision_restored", "jamming", "jamming_cleared"}


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("brak strefy czasowej")
    return dt.timestamp()


def node_flags(flags):
    return {
        "armed": bool(flags & NodeFlag.ARMED),
        "local_alarm": bool(flags & NodeFlag.LOCAL_ALARM),
        "tamper": bool(flags & NodeFlag.TAMPER),
        "jammed": bool(flags & NodeFlag.JAMMED),
        "pending": bool(flags & NodeFlag.PENDING),
    }


@dataclass
class PendingCmd:
    cmd_id: str
    action: str
    cmd: Cmd
    arg: int
    tries: int = 0
    fcnt: int | None = None
    next_try: float = 0.0


@dataclass
class NodeLink:
    """Stan łącza z jednym czujnikiem."""
    entry: object
    armed: bool = True                      # żądany stan uzbrojenia (flaga ARMED w ramkach bramki)
    current: Session | None = None
    pending: Session | None = None          # po JOIN, do pierwszej przyjętej ramki DATA
    link: str = "joining"                   # joining | ok | lost
    last_join_at: float = float("-inf")
    last_join_nonce: bytes | None = None
    last_join_nonce_t: float = float("-inf")
    join_nonces: deque = field(default_factory=lambda: deque(maxlen=JOIN_NONCE_MEMORY))
    seen_events: deque = field(default_factory=lambda: deque(maxlen=EVENT_DEDUP))
    next_poll: float = 0.0
    poll_out: tuple | None = None           # (fcnt, czas) odpytania bez odpowiedzi
    poll_toggle: bool = False
    misses: int = 0
    last_rx: float | None = None
    rssi_up: float | None = None
    status: Status | None = None
    flags: int = 0
    cmds: deque = field(default_factory=deque)
    auth_fail: deque = field(default_factory=deque)
    stats: Counter = field(default_factory=Counter)

    @property
    def label(self):
        return self.entry.label


class Gateway:
    def __init__(self, cfg, registry, radio, uplink, clock=time.monotonic, wall=time.time, rng=os.urandom,
                 hop_key=None, sleep=time.sleep):
        self.cfg = cfg
        self.radio = radio
        self.uplink = uplink
        self.clock, self.wall, self.rng, self.sleep = clock, wall, rng, sleep
        self.started = clock()
        # Skakanie po kanałach: włączone, gdy konfiguracja na to pozwala i jest klucz sieci K_hop.
        self.hop_key = hop_key if cfg.hopping else None
        self.channel = None
        self.dwell = [0.0] * HOP_CHANNELS         # łączny czas na każdym kanale (detektor zagłuszania)
        self.on_since = self.started
        self.valid_dwell = [None] * HOP_CHANNELS  # czas przebywania przy ostatniej poprawnej ramce
        self._tune(HOP_RENDEZVOUS, self.started)
        self.links = {addr: NodeLink(entry, armed=cfg.armed_default) for addr, entry in registry.items()}
        for i, link in enumerate(self.links.values()):
            link.next_poll = self.started + 1.0 + i * 0.37      # rozłożenie odpytań w czasie
        self.noise = NoiseMonitor(channels=HOP_CHANNELS)
        self.last_noise = float("-inf")
        self.last_gw_status = float("-inf")
        self.alarm_sent = {}
        self.cmd_ids = deque(maxlen=256)
        self.stats = Counter()

    # ------------------------------------------------------------------ pętla
    def run_forever(self):
        log.info("bramka %s: %d czujników, T_poll %d s, skakanie po kanałach %s", self.cfg.gw_id, len(self.links),
                 self.cfg.poll_interval_s, "włączone" if self.hop_key else "wyłączone")
        while True:
            self.step()

    def step(self, rx_timeout=0.05):
        now = self.clock()
        self._tune(self.slot_channel(now), now)
        rx = self.radio.receive(min(rx_timeout, self._until_slot_end(now)))
        if rx is not None:
            self.on_frame(rx)
        now = self.clock()
        if rx is None and now - self.last_noise >= NOISE_SAMPLE_S:
            self.last_noise = now
            rssi = self.radio.rssi()
            k = self.channel
            log.debug("tło %.1f dBm (bazowe %s, kanał %d)", rssi, self.noise.baseline, k)
            change = self.noise.sample(rssi, self._dwell(now), self.valid_dwell[k], channel=k)
            if change:
                mhz = ", ".join(f"{hop.frequency(RADIO, j) / 1e6:.1f}" for j in self.noise.jammed_channels())
                self.alarm(change, None, f"tło {self.noise.baseline:.0f} dBm, kanał {self.noise.last_rssi:.0f} dBm"
                           + (f", zagłuszane kanały [MHz]: {mhz}" if mhz else ""))
                self.publish_gw_status(now)
        for cmd in self.uplink.commands():
            self.on_command(cmd, now)
        self.tick(now)
        if now - self.last_gw_status >= GW_STATUS_PERIOD_S:
            self.publish_gw_status(now)

    # ------------------------------------------------------------------ kanały (rozdz. 8.5)
    def net_ms(self, t):
        """Czas sieci [ms, uint32]: zegar bramki od jej startu."""
        return int((t - self.started) * 1000) & 0xFFFFFFFF

    def slot_channel(self, t):
        if self.hop_key is None:
            return HOP_RENDEZVOUS
        return hop.channel(self.hop_key, hop.slot_of(self.net_ms(t)))

    def _tune(self, k, now):
        if k == self.channel:
            return
        if self.channel is not None:
            self.dwell[self.channel] += now - self.on_since
        self.on_since, self.channel = now, k
        self.radio.set_channel(k)

    def _dwell(self, now):
        return self.dwell[self.channel] + (now - self.on_since)

    def _until_slot_end(self, now):
        if self.hop_key is None:
            return float("inf")
        return max(0.001, (HOP_SLOT_MS - hop.phase(self.net_ms(now))) / 1000)

    def _wait_tx_window(self):
        """Nadawanie tylko w oknie slotu, z zapasem na odpowiedź węzła (hop.tx_delay_ms)."""
        if self.hop_key is None:
            return
        delay = hop.tx_delay_ms(self.net_ms(self.clock()), HOP_REPLY_MS)
        if delay:
            self.sleep(delay / 1000)
        now = self.clock()
        self._tune(self.slot_channel(now), now)

    # ------------------------------------------------------------------ odbiór
    def on_frame(self, rx):
        try:
            hdr, _, _ = split(rx.data)
        except FrameError as e:
            self.stats[f"frame_{e.kind}"] += 1
            return
        if hdr.dst != ADDR_GATEWAY:
            return
        link = self.links.get(hdr.src)
        if link is None:
            self.stats["unknown_node"] += 1
            log.warning("ramka od nieznanego adresu 0x%04X (rssi %.0f)", hdr.src, rx.rssi)
            return
        if hdr.fclass == FrameClass.JOIN_REQ:
            self.on_join(link, rx)
        elif hdr.fclass == FrameClass.DATA:
            self.on_data(link, hdr, rx)
        else:
            self.auth_failure(link, rx.t, "JOIN_ACK wysłany do bramki")

    def on_join(self, link, rx):
        entry = link.entry
        try:
            req = open_join_request(entry.key, rx.data)
        except (crypto.AuthError, FrameError) as e:
            self.auth_failure(link, rx.t, f"JOIN_REQ odrzucony: {e}")
            return
        if req.nonce_n == link.last_join_nonce and rx.t - link.last_join_nonce_t < JOIN_BURST_COPY_S:
            link.stats["join_burst_copy"] += 1      # węzeł nadaje JOIN_REQ seriami na wszystkich kanałach
            return
        if req.nonce_n in link.join_nonces:
            self.auth_failure(link, rx.t, "powtórzony JOIN_REQ (ten sam nonce_n)")
            return
        link.join_nonces.append(req.nonce_n)
        link.last_join_nonce, link.last_join_nonce_t = req.nonce_n, rx.t
        if entry.uid is not None and req.uid != entry.uid:
            self.alarm("uid_mismatch", link, f"UID {req.uid.hex().upper()} zamiast {entry.uid.hex().upper()}")
            return
        if entry.uid is None:
            log.warning("[%s] JOIN bez przypiętego UID (UID %s): przypnij tools/provision_node.py --uid",
                        link.label, req.uid.hex().upper())
        if rx.t - link.last_join_at < JOIN_MIN_INTERVAL_MS / 1000:
            link.stats["join_rate_limited"] += 1
            log.warning("[%s] JOIN_REQ za szybko po poprzednim: pominięty", link.label)
            return
        link.last_join_at = rx.t

        # JOIN_ACK: po końcu serii JOIN_REQ (węzeł słucha dopiero potem), zawsze na kanale spotkań.
        # Zegar sesji startuje z końcem nadawania JOIN_ACK; t_net w ramce to czas sieci w tej chwili.
        wait = rx.t + hop.join_ack_delay_ms(self.channel) / 1000 - self.clock()
        if wait > 0:
            self.sleep(wait)
        now = self.clock()
        self._tune(HOP_RENDEZVOUS, now)
        t_end = now + FRAME_AIRTIME_S
        nonce_g = self.rng(8)
        flags = (GwFlag.ARMED if link.armed else 0) | (GwFlag.HOP if self.hop_key else 0)
        frame = build_join_accept(entry.key, entry.addr, req.nonce_n, nonce_g, self.cfg.poll_interval_s,
                                  flags, self.net_ms(t_end) if self.hop_key else 0)
        if not self.radio.send(frame):
            log.warning("[%s] JOIN_ACK nie wysłany (limit 1 %% albo radio)", link.label)
            return
        k_s, sid = crypto.derive_session(entry.key, entry.addr, req.nonce_n, nonce_g)
        link.pending = Session(k_s, sid, ADDR_GATEWAY, entry.addr, started_at=t_end)
        # Pierwsze odpytanie dopiero po T_poll: czujnik zaraz po JOIN_ACK wysyła STATUS, a POLL
        # nadany w tej samej chwili zderzał się z nim (łącze półdupleksowe; test na sprzęcie).
        link.next_poll = self.clock() + self.cfg.poll_interval_s
        link.poll_out = None
        link.stats["joins"] += 1
        log.info("[%s] JOIN: fw %04X, sesja oczekująca sid 0x%02X, rssi %.0f",
                 link.label, req.fw_version, sid, rx.rssi)

    def on_data(self, link, hdr, rx):
        candidates = [s for s in (link.pending, link.current) if s is not None and s.sid == hdr.sid]
        if not candidates:
            link.stats["session_mismatch"] += 1
            log.debug("[%s] ramka z nieznanej sesji sid 0x%02X", link.label, hdr.sid)
            return
        error = None
        for s in candidates:
            try:
                r = s.open(rx.data, now=rx.t)
            except (crypto.AuthError, ReplayError, StaleError, MessageError, FrameError) as e:
                error = e
                continue
            if s is link.pending:
                link.current, link.pending = s, None
                link.poll_out, link.misses = None, 0
                link.next_poll = rx.t + self.cfg.poll_interval_s
                log.info("[%s] sesja sid 0x%02X potwierdzona", link.label, s.sid)
            self.on_message(link, s, r, rx)
            return
        self.auth_failure(link, rx.t, f"{type(error).__name__}: {error}")

    def on_message(self, link, s, r, rx):
        now = rx.t
        log.debug("[%s] <- %s fcnt %d flagi 0x%02X rssi %.0f", link.label, type(r.msg).__name__, r.header.fcnt,
                  r.flags, rx.rssi)
        self.valid_dwell[self.channel] = self._dwell(now)
        link.last_rx, link.rssi_up, link.flags = now, rx.rssi, r.flags
        link.poll_out = None
        if link.link == "lost":
            self.alarm("supervision_restored", link, "czujnik znów odpowiada")
        changed = link.link != "ok"
        link.link, link.misses = "ok", 0
        if changed:
            self.publish_gw_status(now)
        msg = r.msg

        if isinstance(msg, Status):
            link.status = msg
            self.publish_node_status(link, s, now)
            return
        if changed:
            self.publish_node_status(link, s, now)

        if isinstance(msg, (Event, Tamper)):
            self.send(link, s, Ack(r.header.fcnt, msg.event_id), now, reply_to=rx.t)   # zawsze: węzeł przestaje ponawiać
            if msg.event_id in link.seen_events:
                link.stats["event_duplicate"] += 1
                return
            link.seen_events.append(msg.event_id)
            self.publish_event(link, s, r, rx)
        elif isinstance(msg, Ack):
            if link.cmds and link.cmds[0].fcnt == msg.acked_fcnt:
                c = link.cmds.popleft()
                log.info("[%s] komenda %s potwierdzona", link.label, c.action)
                self.cmd_result(c.cmd_id, "done", f"potwierdzona po {c.tries} próbach")
        else:
            log.warning("[%s] nieoczekiwana wiadomość od czujnika: %s", link.label, type(msg).__name__)

    # ------------------------------------------------------------------ harmonogram
    def poll_session(self, link):
        """Sesja do odpytania. Sesja oczekująca dostaje co drugie odpytanie, gdy bieżąca milknie:
        tak węzeł po restarcie szybko potwierdza nową sesję, a powtórzony JOIN_REQ nie zrywa łącza."""
        if link.pending is None:
            return link.current
        if link.current is None:
            return link.pending
        if link.misses >= 1:
            link.poll_toggle = not link.poll_toggle
            return link.pending if link.poll_toggle else link.current
        return link.current

    def tick(self, now):
        for link in self.links.values():
            if link.pending is not None and now - link.pending.started_at > PENDING_SESSION_TTL_S:
                log.warning("[%s] sesja oczekująca sid 0x%02X wygasła bez potwierdzenia", link.label, link.pending.sid)
                link.pending = None
            if link.current is not None and now - link.current.started_at > SESSION_MAX_AGE_S + 3600:
                log.warning("[%s] sesja przeterminowana, czekam na JOIN", link.label)
                link.current = None
            if link.current is None and link.pending is None:
                continue

            if now >= link.next_poll:
                link.next_poll = now + self.cfg.poll_interval_s
                if link.poll_out is not None:
                    link.misses += 1
                    link.stats["poll_missed"] += 1
                    if link.misses == SUPERVISION_MISSES:
                        link.link = "lost"
                        self.alarm("supervision_lost", link, f"{SUPERVISION_MISSES} odpytania bez odpowiedzi")
                        self.publish_gw_status(now)
                        self.publish_node_status(link, link.current or link.pending, now)
                s = self.poll_session(link)
                if self.send(link, s, Poll(), now):
                    link.poll_out = (s.tx_fcnt, now)
                    log.debug("[%s] -> POLL fcnt %d (kanał %d, faza %d ms)", link.label, s.tx_fcnt, self.channel,
                              hop.phase(self.net_ms(self.clock())))

            if link.cmds and now >= link.cmds[0].next_try:
                c = link.cmds[0]
                if c.tries > MAX_RETRIES:
                    link.cmds.popleft()
                    self.cmd_result(c.cmd_id, "failed", f"brak ACK po {c.tries} próbach")
                    continue
                s = link.current or link.pending
                c.tries += 1
                c.next_try = now + ACK_TIMEOUT_MS / 1000 + random.uniform(0.1, 0.5)
                if self.send(link, s, Command(c.cmd, c.arg), now):
                    c.fcnt = s.tx_fcnt

    def send(self, link, s, msg, now, reply_to=None):
        if reply_to is not None:
            # Odpowiedź na ramkę węzła najwcześniej RG_REPLY_DELAY_MS po niej. Węzeł po nadaniu potrzebuje
            # chwili, zanim znów odbiera: na sprzęcie ACK wysłane po kilku ms ginęły prawie wszystkie, a
            # JOIN_ACK po 2 ms co trzeci (po 30 ms: 100 %). docs/02-protokol.md, rozdz. 8.2.
            wait = reply_to + REPLY_DELAY_MS / 1000 - self.clock()
            if wait > 0:
                self.sleep(wait)
        self._wait_tx_window()
        flags = (GwFlag.ARMED if link.armed else 0) | (GwFlag.HOP if self.hop_key else 0)
        frame = s.seal(msg, flags, now=self.clock())        # znacznik czasu tuż przed nadaniem
        if self.radio.send(frame):
            return True
        link.stats["tx_failed"] += 1
        log.warning("[%s] nadawanie %s nieudane (limit 1 %% albo radio)", link.label, type(msg).__name__)
        return False

    # ------------------------------------------------------------------ komendy z centrali
    def on_command(self, cmd, now):
        cmd_id = cmd.get("cmd_id") if isinstance(cmd, dict) else None
        if not isinstance(cmd_id, str) or not 0 < len(cmd_id) <= 64:
            log.warning("komenda bez poprawnego cmd_id: odrzucona")
            return
        try:
            if cmd.get("v") != 1:
                raise ValueError("nieobsługiwana wersja")
            if cmd_id in self.cmd_ids:
                raise ValueError("powtórzony cmd_id")
            self.cmd_ids.append(cmd_id)
            age = self.wall() - parse_iso(str(cmd["issued_at"]))
            if age > CMD_MAX_AGE_S or age < -CMD_FUTURE_TOLERANCE_S:
                raise ValueError(f"komenda przeterminowana (wiek {age:.0f} s)")
            link = next((l for l in self.links.values() if l.label == str(cmd["node"]).upper()), None)
            if link is None:
                raise ValueError(f"nieznany węzeł {cmd['node']}")
            action = cmd["action"]
            if action not in ACTIONS:
                raise ValueError(f"nieznana akcja {action}")
            arg = int(cmd.get("arg") or 0)
            if not 0 <= arg <= 255:
                raise ValueError("argument poza zakresem 0..255")
            if len(link.cmds) >= CMD_QUEUE_MAX:
                raise ValueError("kolejka komend węzła pełna")
        except (KeyError, TypeError, ValueError) as e:
            log.warning("komenda %s odrzucona: %s", cmd_id, e)
            self.cmd_result(cmd_id, "rejected", str(e))
            return

        if action in ("arm", "disarm"):
            link.armed = action == "arm"
        log.info("[%s] komenda %s (%s)", link.label, action, cmd_id)
        if link.current is None and link.pending is None:
            if action in ("arm", "disarm"):
                self.cmd_result(cmd_id, "done", "brak sesji: węzeł dostanie stan przy JOIN")
            else:
                self.cmd_result(cmd_id, "failed", "brak sesji z węzłem")
            return
        link.cmds.append(PendingCmd(cmd_id, action, ACTIONS[action], arg, next_try=now))

    # ------------------------------------------------------------------ alarmy i publikacja
    def auth_failure(self, link, now, why):
        link.stats["auth_fail"] += 1
        log.warning("[%s] odrzucona ramka: %s", link.label, why)
        link.auth_fail.append(now)
        while link.auth_fail and now - link.auth_fail[0] > AUTH_FAIL_WINDOW_S:
            link.auth_fail.popleft()
        if len(link.auth_fail) >= AUTH_FAIL_THRESHOLD:
            self.alarm("auth_failures", link, f"{len(link.auth_fail)} odrzuconych ramek w {AUTH_FAIL_WINDOW_S} s, ostatnia: {why}")

    def alarm(self, kind, link, detail):
        key = (kind, link.label if link else None)
        now = self.clock()
        if kind not in REPEATABLE_ALARMS and now - self.alarm_sent.get(key, float("-inf")) < ALARM_REPEAT_S:
            return
        self.alarm_sent[key] = now
        log.warning("ALARM %s %s: %s", kind, key[1] or "", detail)
        self.uplink.publish("alarm", {"v": 1, "ts": iso(self.wall()), "kind": kind, "node": key[1], "detail": detail})

    def session_wall(self, s, t_ms):
        """Czas z zegara sesji węzła -> czas bezwzględny (rozdz. 10)."""
        mono = s.started_at + (t_ms - s.offset_ms) / 1000
        return mono + (self.wall() - self.clock())

    def publish_event(self, link, s, r, rx):
        msg = r.msg
        body = {"v": 1, "ts": iso(self.wall()), "event_id": msg.event_id, "via_poll": bool(r.flags & NodeFlag.RESPONSE),
                "rssi_dbm": round(rx.rssi), "flags": node_flags(r.flags)}
        if isinstance(msg, Event):
            body.update(kind="pulses", pulses=[iso(self.session_wall(s, t)) for t in msg.pulse_times_ms()],
                        deltas_ms=list(msg.deltas_ms))
            log.info("[%s] EVENT %d: %d impulsów%s", link.label, msg.event_id, len(msg.deltas_ms) + 1,
                     " (alarm lokalny)" if r.flags & NodeFlag.LOCAL_ALARM else "")
        else:
            body.update(kind="tamper", opened=msg.opened, at=iso(self.session_wall(s, msg.t_change_ms)))
            log.info("[%s] TAMPER %d: obudowa %s", link.label, msg.event_id, "otwarta" if msg.opened else "zamknięta")
        self.uplink.publish(f"node/{link.label}/event", body)

    def publish_node_status(self, link, s, now):
        st = link.status
        body = {"v": 1, "ts": iso(self.wall()), "link": link.link, "armed_requested": link.armed,
                "rssi_up_dbm": None if link.rssi_up is None else round(link.rssi_up),
                "rssi_down_dbm": st.rssi_poll if st else None, "noise_floor_dbm": st.noise_floor if st else None,
                "pulse_total": st.pulse_total if st else None, "pending": st.pending if st else None,
                "uptime_s": st.uptime_s if st else None,
                "session_age_s": None if s is None else round(now - s.started_at),
                "flags": node_flags(link.flags)}
        self.uplink.publish(f"node/{link.label}/status", body)

    def publish_gw_status(self, now):
        self.last_gw_status = now
        self.uplink.publish("status", {
            "v": 1, "state": "online", "ts": iso(self.wall()), "uptime_s": round(now - self.started),
            "noise_floor_dbm": None if self.noise.baseline is None else round(self.noise.baseline),
            "jamming": self.noise.jamming,
            "jammed_channels_mhz": [round(hop.frequency(RADIO, k) / 1e6, 1) for k in self.noise.jammed_channels()],
            "hopping": self.hop_key is not None,
            "radio": self.radio.counters() if hasattr(self.radio, "counters") else {},
            "nodes": [{"node": l.label, "name": l.entry.name, "link": l.link} for l in self.links.values()],
        }, retain=True)

    def cmd_result(self, cmd_id, status, detail):
        self.uplink.publish("cmd/result", {"v": 1, "cmd_id": cmd_id, "status": status, "detail": detail})
