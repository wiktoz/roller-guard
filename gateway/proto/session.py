"""Sesja łącza po jednej stronie (węzeł albo bramka): szyfrowanie ramek DATA i ochrona przed powtórzeniem.

Kolejność sprawdzeń przy odbiorze jest celowa: najpierw to, co tanie i nie wymaga klucza,
na końcu znacznik czasu. Stan sesji (licznik, przesunięcie zegara) zmienia się dopiero
po przyjęciu ramki, więc podrobiona ramka nie może go przestawić.
"""
import time
from dataclasses import dataclass

from . import crypto, messages
from .constants import TIME_WINDOW_MS, FrameClass
from .frame import FrameError, Header, data_nonce, split


class ReplayError(Exception):
    """fcnt nie większy od ostatnio przyjętego: powtórzenie albo ramka spóźniona."""


class StaleError(Exception):
    """Znacznik czasu poza oknem: ramka nagrana i odtworzona później (atak typu RollJam)."""


class SessionMismatch(Exception):
    """Ramka z innej sesji (sid się nie zgadza), np. sprzed restartu węzła."""


@dataclass(frozen=True)
class Received:
    header: Header
    msg: object
    flags: int
    t_ms: int


class Session:
    """Stan jednej sesji: klucz, sid, liczniki w obu kierunkach i przesunięcie zegara drugiej strony."""

    def __init__(self, key, sid, local_addr, peer_addr, started_at=None, time_window_ms=TIME_WINDOW_MS):
        self.key = bytes(key)
        self.sid = sid
        self.local = local_addr
        self.peer = peer_addr
        self.started_at = time.monotonic() if started_at is None else started_at
        self.time_window_ms = time_window_ms
        self.tx_fcnt = 0            # ostatnio nadany
        self.rx_fcnt = 0            # ostatnio przyjęty
        self.offset_ms = 0.0        # śledzone przesunięcie zegara drugiej strony
        self.rx_count = 0

    def elapsed_ms(self, now=None):
        now = time.monotonic() if now is None else now
        return int(round((now - self.started_at) * 1000))

    def age_s(self, now=None):
        return self.elapsed_ms(now) / 1000

    def seal(self, msg, flags=0, now=None):
        """Wiadomość -> gotowa ramka 44 B. Każde wywołanie zużywa nowy fcnt (także ponowienia)."""
        self.tx_fcnt += 1
        hdr = Header(FrameClass.DATA, self.local, self.peer, self.tx_fcnt, self.sid)
        plaintext = messages.encode(msg, flags, self.elapsed_ms(now) & 0xFFFFFFFF)
        return hdr.pack() + crypto.seal(self.key, data_nonce(hdr), hdr.aad(), plaintext)

    def open(self, frame, now=None):
        """Ramka -> Received. Rzuca FrameError, SessionMismatch, ReplayError, AuthError, MessageError, StaleError."""
        hdr, payload, mic = split(frame)
        if hdr.fclass != FrameClass.DATA:
            raise FrameError("class", f"oczekiwano DATA, jest {hdr.fclass.name}")
        if hdr.src != self.peer or hdr.dst != self.local:
            raise FrameError("route", f"ramka 0x{hdr.src:04X}->0x{hdr.dst:04X} nie należy do tej sesji")
        if hdr.sid != self.sid:
            raise SessionMismatch(f"sid 0x{hdr.sid:02X} zamiast 0x{self.sid:02X}")
        if hdr.fcnt <= self.rx_fcnt:
            raise ReplayError(f"fcnt {hdr.fcnt} <= ostatni przyjęty {self.rx_fcnt}")

        plain = messages.decode(crypto.unseal(self.key, data_nonce(hdr), hdr.aad(), payload + mic))

        skew = plain.t_ms - self.elapsed_ms(now)
        if abs(skew - self.offset_ms) > self.time_window_ms:
            raise StaleError(f"znacznik czasu odbiega o {skew - self.offset_ms:+.0f} ms")

        self.rx_fcnt = hdr.fcnt
        self.offset_ms += (skew - self.offset_ms) / 8     # powolne śledzenie dryfu zegara
        self.rx_count += 1
        return Received(hdr, plain.msg, plain.flags, plain.t_ms)
