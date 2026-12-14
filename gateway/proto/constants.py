"""Stałe protokołu radiowego Roller Guard, wersja 1.

Źródłem prawdy jest common/rg_protocol.h, z którego korzysta firmware czujnika.
Test tests/test_constants.py pilnuje, żeby obie strony się nie rozjechały.
"""
from enum import IntEnum, IntFlag

# ---------------------------------------------------------------- ramka
VERSION = 1
NET_ID = 0x5A

FRAME_LEN = 44
HDR_LEN = 12
AAD_LEN = 11            # nagłówek bez pola ttl
PAYLOAD_LEN = 24
MIC_LEN = 8
BODY_LEN = 18

KEY_LEN = 16
NONCE_LEN = 13
JOIN_NONCE_LEN = 8
UID_LEN = 12

ADDR_GATEWAY = 0x0000
ADDR_BROADCAST = 0xFFFF
TTL_DEFAULT = 0
TTL_MAX = 2

KDF_LABEL = b"RG1"
KDF_LABEL_LEN = 3

# ---------------------------------------------------------------- zdarzenia
EVENT_MAX_PULSES = 6

# ---------------------------------------------------------------- czasy
POLL_INTERVAL_S = 5
SUPERVISION_MISSES = 3
ACK_TIMEOUT_MS = 250
REPLY_DELAY_MS = 30
MAX_RETRIES = 3
TIME_WINDOW_MS = 2000
SESSION_MAX_AGE_S = 86400
JOIN_MIN_INTERVAL_MS = 2000

# ---------------------------------------------------------------- skakanie po kanałach (rozdz. 8.5)
HOP_CHANNELS = 5
HOP_RENDEZVOUS = 2
HOP_SLOT_MS = 1000
HOP_GUARD_MS = 100
HOP_REPLY_MS = 100
HOP_BURST_STEP_MS = 40
HOP_JOIN_DELAY_MS = 30
HOP_MAX_CORR_MS = 250
HOP_MAX_DRIFT_PPM = 20000
HOP_LABEL = b"RGHOP"
HOP_LABEL_LEN = 5

# ---------------------------------------------------------------- lokalna logika czujnika
PULSE_WINDOW_MS = 2000
PULSE_ALARM_COUNT = 3
PULSE_GATHER_MS = 300


class FrameClass(IntEnum):
    """Klasa ramki: młodsze 4 bity bajtu 0. W C: RG_CLASS_*."""
    JOIN_REQ = 0
    JOIN_ACK = 1
    DATA = 2


class MsgType(IntEnum):
    """Typ wiadomości w zaszyfrowanym ładunku DATA. W C: RG_MSG_*."""
    EVENT = 0x01
    TAMPER = 0x02
    STATUS = 0x03
    ACK = 0x10
    POLL = 0x11
    CMD = 0x12


class Cmd(IntEnum):
    """Komendy bramki do węzła. W C: RG_CMD_*."""
    ARM = 1
    DISARM = 2
    IDENTIFY = 3
    REKEY = 4


class NodeFlag(IntFlag):
    """Bajt flag w ramkach węzła. W C: RG_NF_*."""
    ARMED = 0x01
    LOCAL_ALARM = 0x02
    TAMPER = 0x04
    JAMMED = 0x08
    PENDING = 0x10
    RESPONSE = 0x20


class GwFlag(IntFlag):
    """Bajt flag w ramkach bramki. W C: RG_GF_*."""
    ARMED = 0x01
    HOP = 0x02
