"""Symulacja eteru i czujnika: testy bramki bez sprzętu, tryb demo (--sim) i poligon dla testów ataków.

SimNode to uproszczony odpowiednik firmware (node/firmware/apps/roller_node.c) zbudowany
na tej samej bibliotece proto. SimAir łączy bramkę z czujnikami, pozwala gubić ramki,
zagłuszać kanał, podsłuchiwać (air.captured) i wstrzykiwać własne ramki (air.inject).
Eter zna kanały: ramka dociera tylko do odbiornika nastrojonego na kanał nadawcy (skakanie, rozdz. 8.5).
"""
import os
import random
import time
from collections import deque
from dataclasses import dataclass

from proto import crypto, hop
from proto.constants import (ACK_TIMEOUT_MS, ADDR_GATEWAY, HOP_MAX_CORR_MS, HOP_RENDEZVOUS, MAX_RETRIES,
                             SUPERVISION_MISSES, Cmd, FrameClass, GwFlag, NodeFlag)
from proto.frame import FrameError, split
from proto.join import build_join_request, open_join_accept
from proto.messages import Ack, Command, Event, MessageError, Poll, Status, Tamper
from proto.session import ReplayError, Session, SessionMismatch, StaleError

from .radio import RxFrame


class FakeClock:
    """Zegar sterowany ręcznie: zegar monotoniczny i ścienny przesunięte o stałą."""

    def __init__(self, t=1000.0, wall0=1_765_600_000.0):
        self.t, self.wall0 = t, wall0

    def __call__(self):
        return self.t

    def wall(self):
        return self.wall0 + self.t

    def advance(self, dt):
        self.t += dt


@dataclass
class _Pending:
    msg: object
    t0: float               # chwila zdarzenia (zegar monotoniczny)
    deltas: tuple = ()
    tries: int = 0
    next_try: float = 0.0


class SimNode:
    def __init__(self, entry, clock, uid=None, rng=os.urandom, fw_version=0x0100, hop_key=None, clock_drift=0.0):
        self.entry, self.clock, self.rng, self.fw = entry, clock, rng, fw_version
        self.hop_key = hop_key
        self.clock_drift = clock_drift  # błąd zegara węzła dla skakania (0.009 = +0,9 %, jak MSI na sprzęcie)
        self.net = None                 # hop.NodeClock po JOIN_ACK z flagą HOP
        self.deferred = deque()         # (wiadomość, flagi) czekające na okno nadawania slotu
        self.uid = uid or entry.uid or bytes(12)
        self.outbox = []
        self.session = None
        self.nonce_n = None
        self.join_next = clock()
        self.join_attempt = 0
        self.poll_interval = 5
        self.last_rx = None
        self.confirmed = False
        self.armed = True
        self.local_alarm = False
        self.tamper_open = False
        self.queue = deque()
        self.next_event_id = int.from_bytes(rng(2), "big") or 1
        self.pulse_total = 0
        self.rejected = 0
        self.powered = True
        self.boot = clock()

    # -------------------------------------------------- akcje "fizyczne"
    def press(self, pulses=1, spacing_ms=150):
        now = self.clock()
        self.pulse_total += pulses
        if self.armed and pulses >= 3 and spacing_ms * (pulses - 1) <= 2000:
            self.local_alarm = True
        self._queue(Event(self._event_id(), 0, (spacing_ms,) * (pulses - 1)), now)

    def toggle_case(self):
        self.tamper_open = not self.tamper_open
        self._queue(Tamper(self._event_id(), self.tamper_open, 0), self.clock())

    def reboot(self):
        """Restart: znika sesja i kolejka, nowy losowy początek numeracji zdarzeń."""
        self.__init__(self.entry, self.clock, self.uid, self.rng, self.fw, self.hop_key)

    # -------------------------------------------------- radio
    def _ms(self, now):
        return int(round(now * 1000 * (1 + self.clock_drift)))

    def channel(self, now):
        """Kanał, na którym węzeł teraz słucha i nadaje."""
        if self.net is None:
            return HOP_RENDEZVOUS
        return hop.channel(self.hop_key, hop.slot_of(self.net.now(self._ms(now))))

    def receive(self, frame, now):
        if not self.powered:
            return
        try:
            hdr, _, _ = split(frame)
        except FrameError:
            return
        if hdr.dst != self.entry.addr:
            return
        if hdr.fclass == FrameClass.JOIN_ACK and self.session is None and self.nonce_n is not None:
            try:
                acc = open_join_accept(self.entry.key, self.entry.addr, self.nonce_n, frame)
            except (crypto.AuthError, FrameError):
                self.rejected += 1
                return
            k_s, sid = crypto.derive_session(self.entry.key, self.entry.addr, self.nonce_n, acc.nonce_g)
            self.nonce_n = None
            self.session = Session(k_s, sid, self.entry.addr, ADDR_GATEWAY, started_at=now)
            self.net = None
            if acc.flags & GwFlag.HOP and self.hop_key is not None:
                self.net = hop.NodeClock(acc.t_net, self._ms(now), HOP_MAX_CORR_MS)
            self.deferred.clear()
            self.poll_interval = acc.poll_interval_s
            self.armed = bool(acc.flags & GwFlag.ARMED)
            self.last_rx, self.confirmed = now, False
            self._send(Status(0, self.pulse_total, 0, len(self.queue), -60, -110, 0), 0, now)
            return
        if hdr.fclass != FrameClass.DATA or self.session is None:
            return
        try:
            r = self.session.open(frame, now)
        except (crypto.AuthError, ReplayError, StaleError, SessionMismatch, MessageError, FrameError):
            self.rejected += 1
            return
        self.last_rx, self.confirmed = now, True
        if self.net is not None:
            self.net.update(self._ms(now), r.t_ms, 0)       # eter symulacji nie ma czasu nadawania
        msg = r.msg
        if not isinstance(msg, Command):
            self._set_armed(bool(r.flags & GwFlag.ARMED))
        if isinstance(msg, Poll):
            if self.queue:
                self._send_pending(self.queue[0], NodeFlag.RESPONSE, now)
            else:
                self._send(Status(r.header.fcnt, self.pulse_total, 0, 0, -60, -110, int(now - self.boot)), NodeFlag.RESPONSE, now)
        elif isinstance(msg, Ack):
            if self.queue and self.queue[0].msg.event_id == msg.event_id:
                self.queue.popleft()
                if self.queue:
                    self.queue[0].next_try = now
        elif isinstance(msg, Command):
            self._send(Ack(r.header.fcnt), 0, now)
            if msg.cmd == Cmd.ARM:
                self._set_armed(True)
            elif msg.cmd == Cmd.DISARM:
                self._set_armed(False)
            elif msg.cmd == Cmd.REKEY:
                self.session, self.net = None, None
                self.join_next = now

    def tick(self, now):
        if not self.powered:
            return
        if self.session is None:
            if now >= self.join_next:
                self.nonce_n = self.rng(8)
                frame = build_join_request(self.entry.key, self.entry.addr, self.nonce_n, self.uid, self.fw)
                for k in hop.join_burst():                  # seria na wszystkich kanałach, spotkań na końcu
                    self.outbox.append((k, frame))
                self.join_next = now + min(30.0, 2.0 * 2 ** min(self.join_attempt, 4)) + random.uniform(0, 1)
                self.join_attempt += 1
            return
        if now - self.last_rx > SUPERVISION_MISSES * self.poll_interval + 1:
            self.session, self.net, self.join_next, self.join_attempt = None, None, now, 0
            return
        while self.deferred and self._tx_open(now):
            msg, flags = self.deferred.popleft()
            self.outbox.append((self.channel(now), self.session.seal(msg, flags, now)))
        if self.queue:
            p = self.queue[0]
            if p.tries <= MAX_RETRIES and now >= p.next_try:
                p.tries += 1
                p.next_try = now + ACK_TIMEOUT_MS / 1000 + random.uniform(0.1, 0.5)
                self._send_pending(p, 0, now)

    # -------------------------------------------------- pomocnicze
    def _event_id(self):
        eid = self.next_event_id
        self.next_event_id = (self.next_event_id % 0xFFFF) + 1
        return eid

    def _queue(self, msg, now):
        self.queue.append(_Pending(msg, now, next_try=now))
        self.queue[0].tries = 0

    def _set_armed(self, armed):
        self.armed = armed
        if not armed:
            self.local_alarm = False

    def _flags(self):
        f = 0
        f |= NodeFlag.ARMED if self.armed else 0
        f |= NodeFlag.LOCAL_ALARM if self.local_alarm else 0
        f |= NodeFlag.TAMPER if self.tamper_open else 0
        f |= NodeFlag.PENDING if self.queue else 0
        return f

    def _send_pending(self, p, extra, now):
        t_rel = int(round((p.t0 - self.session.started_at) * 1000))
        m = p.msg
        msg = Event(m.event_id, t_rel, m.deltas_ms) if isinstance(m, Event) else Tamper(m.event_id, m.opened, t_rel)
        self._send(msg, extra, now)

    def _tx_open(self, now):
        return self.net is None or hop.tx_delay_ms(self.net.now(self._ms(now))) == 0

    def _send(self, msg, extra, now):
        if not self._tx_open(now):
            self.deferred.append((msg, self._flags() | extra))
            return
        self.outbox.append((self.channel(now), self.session.seal(msg, self._flags() | extra, now)))


class SimAir:
    """Eter między radiem bramki (ten obiekt) a czujnikami SimNode."""

    def __init__(self, clock, nodes=(), loss=0.0, realtime=False, noise_dbm=-112.0, seed=None):
        self.clock = clock
        self.nodes = list(nodes)
        self.loss = loss
        self.realtime = realtime
        self.noise = noise_dbm
        self.jam = False                # zagłuszanie wszystkich kanałów
        self.jam_channels = set()       # zagłuszanie wąskopasmowe wybranych kanałów
        self.channel = HOP_RENDEZVOUS   # kanał radia bramki
        self.drop_next_downlink = 0
        self.drop_next_uplink = 0
        self.rx = deque()
        self.captured = []              # (kierunek, ramka): podsłuch wszystkiego, co było w eterze
        self.rand = random.Random(seed)
        self.script = None              # opcjonalnie f(now): scenariusz demo (impulsy co jakiś czas)

    def _lost(self, k):
        return self.jam or k in self.jam_channels or self.rand.random() < self.loss

    def set_channel(self, k):
        self.channel = k

    # interfejs radia bramki
    def send(self, frame):
        now = self.clock()
        self.captured.append(("down", bytes(frame)))
        if self.drop_next_downlink:
            self.drop_next_downlink -= 1
            return True
        if not self._lost(self.channel):
            for n in self.nodes:
                if n.channel(now) == self.channel:
                    n.receive(frame, now)
        self._collect()
        return True

    def receive(self, timeout):
        now = self.clock()
        if self.script:
            self.script(now)
        for n in self.nodes:
            n.tick(now)
        self._collect()
        if self.rx:
            return self.rx.popleft()
        if self.realtime:
            time.sleep(timeout)
        else:
            self.clock.advance(timeout)
        return None

    def rssi(self):
        return -40.0 if self.jam or self.channel in self.jam_channels else self.noise + self.rand.uniform(-1, 1)

    # atakujący
    def inject(self, frame, rssi=-50.0):
        self.rx.append(RxFrame(bytes(frame), rssi, self.clock()))

    def _collect(self):
        for n in self.nodes:
            for k, frame in n.outbox:
                self.captured.append(("up", frame))
                if k != self.channel:
                    continue                # bramka słucha na innym kanale
                if self.drop_next_uplink:
                    self.drop_next_uplink -= 1
                    continue
                if not self._lost(k):
                    self.rx.append(RxFrame(frame, -60.0 + self.rand.uniform(-2, 2), self.clock()))
            n.outbox.clear()
