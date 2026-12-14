"""Nagłówek ramki i jej podział na części. Bez kryptografii.

Układ ramki (44 B, wszystkie liczby big-endian):

    0   1  wersja (4 b) | klasa (4 b)    AAD
    1   1  net_id                       AAD
    2   2  src                          AAD
    4   2  dst                          AAD
    6   4  fcnt                         AAD
    10  1  sid                          AAD
    11  1  ttl                          bez ochrony (zmienia go przekaźnik)
    12 24  ładunek (szyfrowany)
    36  8  MIC
"""
import struct
from dataclasses import dataclass

from .constants import (
    AAD_LEN, FRAME_LEN, HDR_LEN, NET_ID, PAYLOAD_LEN, TTL_DEFAULT, TTL_MAX, VERSION, FrameClass,
)

_HDR = struct.Struct(">BBHHIBB")
_DATA_NONCE = struct.Struct(">HHIBB3x")     # src, dst, fcnt, klasa, sid, 3 bajty zerowe
_JOIN_NONCE_HEAD = struct.Struct(">HH")     # src, dst; dalej nonce JOIN (8 B) i klasa
_CLASSES = {c.value for c in FrameClass}


class FrameError(ValueError):
    """Ramka odrzucona przed kryptografią. `kind` mówi dlaczego (do statystyk bramki)."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind        # length | version | foreign | class | ttl | route


@dataclass(frozen=True)
class Header:
    fclass: FrameClass
    src: int
    dst: int
    fcnt: int = 0
    sid: int = 0
    ttl: int = TTL_DEFAULT
    version: int = VERSION
    net_id: int = NET_ID

    def pack(self):
        return _HDR.pack((self.version << 4) | int(self.fclass), self.net_id,
                         self.src, self.dst, self.fcnt, self.sid, self.ttl)

    def aad(self):
        """Część nagłówka chroniona znacznikiem MIC: wszystko poza ttl."""
        return self.pack()[:AAD_LEN]

    @classmethod
    def unpack(cls, data):
        ver_cls, net_id, src, dst, fcnt, sid, ttl = _HDR.unpack_from(data)
        return cls(fclass=ver_cls & 0x0F, src=src, dst=dst, fcnt=fcnt, sid=sid, ttl=ttl,
                   version=ver_cls >> 4, net_id=net_id)


def split(frame, net_id=NET_ID):
    """Waliduje ramkę i zwraca (nagłówek, ładunek 24 B, MIC 8 B).

    Sprawdza wszystko, co da się sprawdzić bez klucza. Ramka z błędem nie dochodzi do kryptografii.
    """
    if len(frame) != FRAME_LEN:
        raise FrameError("length", f"zła długość ramki: {len(frame)} B zamiast {FRAME_LEN} B")
    hdr = Header.unpack(frame)
    if hdr.net_id != net_id:
        raise FrameError("foreign", f"obca sieć: net_id 0x{hdr.net_id:02X}")
    if hdr.version != VERSION:
        raise FrameError("version", f"nieobsługiwana wersja protokołu: {hdr.version}")
    if hdr.fclass not in _CLASSES:
        raise FrameError("class", f"nieznana klasa ramki: {hdr.fclass}")
    if hdr.ttl > TTL_MAX:
        raise FrameError("ttl", f"ttl {hdr.ttl} > {TTL_MAX}")
    hdr = Header(FrameClass(hdr.fclass), hdr.src, hdr.dst, hdr.fcnt, hdr.sid, hdr.ttl, hdr.version, hdr.net_id)
    return hdr, frame[HDR_LEN:HDR_LEN + PAYLOAD_LEN], frame[HDR_LEN + PAYLOAD_LEN:]


def data_nonce(hdr):
    """Nonce CCM ramki DATA: src | dst | fcnt | klasa | sid | 00 00 00 (13 B)."""
    return _DATA_NONCE.pack(hdr.src, hdr.dst, hdr.fcnt, int(hdr.fclass), hdr.sid)


def join_nonce(hdr, nonce):
    """Nonce CCM ramki JOIN_REQ/JOIN_ACK: src | dst | losowy nonce 8 B | klasa (13 B)."""
    return _JOIN_NONCE_HEAD.pack(hdr.src, hdr.dst) + bytes(nonce) + bytes([int(hdr.fclass)])
