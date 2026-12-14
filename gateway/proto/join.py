"""Ustanowienie sesji: JOIN_REQ (węzeł -> bramka) i JOIN_ACK (bramka -> węzeł).

Obie ramki są chronione długoterminowym kluczem węzła K_node. Ładunek (24 B):

    JOIN_REQ:  nonce_n (8 B, jawny, w AAD) | CCM(UID 12 B | wersja fw 2 B | 00 00)
    JOIN_ACK:  nonce_g (8 B, jawny, w AAD) | CCM(nonce_n 8 B | T_poll [s] 2 B | flagi 1 B | t_net 4 B | 00)

t_net: czas sieci [ms] na końcu nadawania JOIN_ACK (proto/hop.py); ma znaczenie przy fladze GwFlag.HOP.

AAD = 11 B nagłówka + jawny nonce. Nonce CCM = src | dst | nonce 8 B | klasa.
Po udanej wymianie obie strony liczą K_s i sid funkcją crypto.derive_session().
"""
import struct
from dataclasses import dataclass

from . import crypto
from .constants import ADDR_GATEWAY, JOIN_NONCE_LEN, UID_LEN, FrameClass
from .frame import FrameError, Header, join_nonce, split

_REQ = struct.Struct(">12sH2x")
_ACK = struct.Struct(">8sHBI1x")


@dataclass(frozen=True)
class JoinRequest:
    node: int
    nonce_n: bytes
    uid: bytes
    fw_version: int


@dataclass(frozen=True)
class JoinAccept:
    node: int
    nonce_n: bytes
    nonce_g: bytes
    poll_interval_s: int
    flags: int
    t_net: int = 0


def build_join_request(k_node, node, nonce_n, uid, fw_version):
    """Węzeł: ramka JOIN_REQ."""
    _check_nonce(nonce_n)
    if len(uid) != UID_LEN:
        raise ValueError(f"UID musi mieć {UID_LEN} B")
    hdr = Header(FrameClass.JOIN_REQ, node, ADDR_GATEWAY)
    return _seal(k_node, hdr, nonce_n, _REQ.pack(bytes(uid), fw_version))


def open_join_request(k_node, frame):
    """Bramka: weryfikuje JOIN_REQ. Klucz wybiera wcześniej po polu src nagłówka."""
    hdr, nonce_n, pt = _open(k_node, frame, FrameClass.JOIN_REQ)
    if hdr.dst != ADDR_GATEWAY:
        raise FrameError("route", "JOIN_REQ nie do bramki")
    _require_zero(pt[_REQ.size - 2:])
    uid, fw_version = _REQ.unpack(pt)
    return JoinRequest(hdr.src, nonce_n, uid, fw_version)


def build_join_accept(k_node, node, nonce_n, nonce_g, poll_interval_s, flags, t_net=0):
    """Bramka: ramka JOIN_ACK. Echo nonce_n wiąże odpowiedź z konkretnym żądaniem."""
    _check_nonce(nonce_n)
    _check_nonce(nonce_g)
    hdr = Header(FrameClass.JOIN_ACK, ADDR_GATEWAY, node)
    return _seal(k_node, hdr, nonce_g, _ACK.pack(bytes(nonce_n), poll_interval_s, int(flags),
                                                               t_net & 0xFFFFFFFF))


def open_join_accept(k_node, node, expected_nonce_n, frame):
    """Węzeł: weryfikuje JOIN_ACK. Echo musi być równe wysłanemu nonce_n, inaczej to stara odpowiedź."""
    hdr, nonce_g, pt = _open(k_node, frame, FrameClass.JOIN_ACK)
    if hdr.src != ADDR_GATEWAY or hdr.dst != node:
        raise FrameError("route", "JOIN_ACK nie od bramki albo nie do tego węzła")
    _require_zero(pt[_ACK.size - 1:])
    echo, poll_interval_s, flags, t_net = _ACK.unpack(pt)
    if echo != bytes(expected_nonce_n):
        raise crypto.AuthError("JOIN_ACK odpowiada na inne żądanie (echo nonce_n się nie zgadza)")
    return JoinAccept(node, echo, nonce_g, poll_interval_s, flags, t_net)


def _seal(k_node, hdr, nonce, plaintext):
    ct = crypto.seal(k_node, join_nonce(hdr, nonce), hdr.aad() + bytes(nonce), plaintext)
    return hdr.pack() + bytes(nonce) + ct


def _open(k_node, frame, expected_class):
    hdr, payload, mic = split(frame)
    if hdr.fclass != expected_class:
        raise FrameError("class", f"oczekiwano {expected_class.name}, jest {hdr.fclass.name}")
    nonce = payload[:JOIN_NONCE_LEN]
    pt = crypto.unseal(k_node, join_nonce(hdr, nonce), hdr.aad() + nonce, payload[JOIN_NONCE_LEN:] + mic)
    return hdr, nonce, pt


def _check_nonce(nonce):
    if len(nonce) != JOIN_NONCE_LEN:
        raise ValueError(f"nonce JOIN musi mieć {JOIN_NONCE_LEN} B")


def _require_zero(pad):
    if any(pad):
        raise crypto.AuthError("niezerowe dopełnienie w ramce JOIN")
