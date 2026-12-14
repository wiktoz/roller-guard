"""Wiadomości w zaszyfrowanym ładunku ramki DATA.

Tekst jawny ładunku (24 B, big-endian):

    0  1  typ wiadomości (MsgType)
    1  1  flagi nadawcy (NodeFlag albo GwFlag)
    2  4  t_ms: czas nadawcy od początku sesji [ms]
    6 18  treść zależna od typu, dopełniona zerami

Dopełnienie musi być zerowe. Odbiorca to sprawdza, żeby rozjazd implementacji C i Pythona
wyszedł od razu, a nie jako cicho źle odczytane pole.
"""
import struct
from dataclasses import dataclass

from .constants import BODY_LEN, EVENT_MAX_PULSES, PAYLOAD_LEN, Cmd, MsgType

_PLAIN_HEAD = struct.Struct(">BBI")


class MessageError(ValueError):
    """Poprawnie uwierzytelniony ładunek, którego nie da się zinterpretować."""


@dataclass(frozen=True)
class Event:
    """Seria impulsów z linki. Czas pierwszego impulsu + odstępy między kolejnymi.

    t_first_ms jest liczony w zegarze sesji i może być ujemny: impuls zarejestrowany przed
    ustanowieniem bieżącej sesji (np. podczas zagłuszania) jest wysyłany po ponownym JOIN.
    """
    TYPE = MsgType.EVENT
    _BODY = struct.Struct(">HBi")       # event_id, liczba impulsów, t_first_ms (ze znakiem); dalej odstępy uint16

    event_id: int
    t_first_ms: int
    deltas_ms: tuple = ()

    def pulse_times_ms(self):
        """Czasy wszystkich impulsów w zegarze sesji nadawcy."""
        times, t = [self.t_first_ms], self.t_first_ms
        for d in self.deltas_ms:
            t += d
            times.append(t)
        return times

    def body(self):
        count = 1 + len(self.deltas_ms)
        if count > EVENT_MAX_PULSES:
            raise MessageError(f"za dużo impulsów w jednym zdarzeniu: {count} > {EVENT_MAX_PULSES}")
        return self._BODY.pack(self.event_id, count, self.t_first_ms) + struct.pack(
            f">{len(self.deltas_ms)}H", *self.deltas_ms)

    @classmethod
    def parse(cls, body):
        event_id, count, t_first = cls._BODY.unpack_from(body)
        if not 1 <= count <= EVENT_MAX_PULSES:
            raise MessageError(f"zła liczba impulsów: {count}")
        deltas = struct.unpack_from(f">{count - 1}H", body, cls._BODY.size)
        return cls(event_id, t_first, tuple(deltas)), cls._BODY.size + 2 * (count - 1)


@dataclass(frozen=True)
class Tamper:
    """Zmiana stanu styku sabotażowego obudowy."""
    TYPE = MsgType.TAMPER
    _BODY = struct.Struct(">HBi")       # event_id, otwarta (0/1), t_change_ms (ze znakiem)

    event_id: int
    opened: bool
    t_change_ms: int

    def body(self):
        return self._BODY.pack(self.event_id, int(self.opened), self.t_change_ms)

    @classmethod
    def parse(cls, body):
        event_id, opened, t_change = cls._BODY.unpack_from(body)
        if opened not in (0, 1):
            raise MessageError(f"zły stan obudowy: {opened}")
        return cls(event_id, bool(opened), t_change), cls._BODY.size


@dataclass(frozen=True)
class Status:
    """Odpowiedź węzła na POLL: stan i statystyki łącza."""
    TYPE = MsgType.STATUS
    _BODY = struct.Struct(">IIHBbbI")   # poll_fcnt, pulse_total, last_event_id, pending, rssi_poll, noise_floor, uptime_s

    poll_fcnt: int          # fcnt odpytania, na które to odpowiedź (wyzwanie-odpowiedź)
    pulse_total: int        # wszystkie impulsy od startu węzła
    last_event_id: int      # ostatnie nadane zdarzenie (EVENT/TAMPER)
    pending: int            # niepotwierdzone zdarzenia w buforze
    rssi_poll: int          # RSSI odebranego POLL [dBm]
    noise_floor: int        # tło RF zmierzone przez węzeł [dBm]
    uptime_s: int

    def body(self):
        return self._BODY.pack(self.poll_fcnt, self.pulse_total, self.last_event_id, self.pending,
                               _int8(self.rssi_poll), _int8(self.noise_floor), self.uptime_s)

    @classmethod
    def parse(cls, body):
        return cls(*cls._BODY.unpack_from(body)), cls._BODY.size


@dataclass(frozen=True)
class Ack:
    """Potwierdzenie ramki. Dla zdarzeń niesie też event_id, bo ponowienia mają nowe fcnt."""
    TYPE = MsgType.ACK
    _BODY = struct.Struct(">IH")        # acked_fcnt, event_id (0 = nie dotyczy)

    acked_fcnt: int
    event_id: int = 0

    def body(self):
        return self._BODY.pack(self.acked_fcnt, self.event_id)

    @classmethod
    def parse(cls, body):
        return cls(*cls._BODY.unpack_from(body)), cls._BODY.size


@dataclass(frozen=True)
class Poll:
    """Odpytanie węzła. Wyzwaniem jest fcnt tej ramki, żądany stan uzbrojenia jest we flagach."""
    TYPE = MsgType.POLL

    def body(self):
        return b""

    @classmethod
    def parse(cls, body):
        return cls(), 0


@dataclass(frozen=True)
class Command:
    """Komenda bramki do węzła."""
    TYPE = MsgType.CMD
    _BODY = struct.Struct(">BB")        # komenda, argument

    cmd: Cmd
    arg: int = 0

    def body(self):
        return self._BODY.pack(int(self.cmd), self.arg)

    @classmethod
    def parse(cls, body):
        cmd, arg = cls._BODY.unpack_from(body)
        try:
            return cls(Cmd(cmd), arg), cls._BODY.size
        except ValueError:
            raise MessageError(f"nieznana komenda: {cmd}") from None


_BY_TYPE = {m.TYPE: m for m in (Event, Tamper, Status, Ack, Poll, Command)}


@dataclass(frozen=True)
class Plain:
    """Odszyfrowany ładunek: wiadomość + flagi i czas nadawcy."""
    msg: object
    flags: int
    t_ms: int


def encode(msg, flags, t_ms):
    """Wiadomość -> 24 B tekstu jawnego."""
    body = msg.body()
    if len(body) > BODY_LEN:
        raise MessageError(f"treść {type(msg).__name__} ma {len(body)} B > {BODY_LEN} B")
    data = _PLAIN_HEAD.pack(int(msg.TYPE), int(flags), t_ms) + body
    return data.ljust(PAYLOAD_LEN, b"\0")


def decode(data):
    """24 B tekstu jawnego -> Plain. Rzuca MessageError przy nieznanym typie lub złym dopełnieniu."""
    if len(data) != PAYLOAD_LEN:
        raise MessageError(f"zła długość ładunku: {len(data)}")
    mtype, flags, t_ms = _PLAIN_HEAD.unpack_from(data)
    cls = _BY_TYPE.get(mtype)
    if cls is None:
        raise MessageError(f"nieznany typ wiadomości: 0x{mtype:02X}")
    body = data[_PLAIN_HEAD.size:]
    msg, used = cls.parse(body)
    if any(body[used:]):
        raise MessageError(f"niezerowe dopełnienie w {cls.__name__}")
    return Plain(msg, flags, t_ms)


def _int8(v):
    return max(-128, min(127, int(v)))
