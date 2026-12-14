"""Wektory testowe protokołu dla firmware: common/rg_test_vectors.h.

Firmware sprawdza je przy starcie (samotest). Dzięki temu zgodność implementacji C i Pythona
jest potwierdzona, zanim cokolwiek trafi w eter.

Regeneracja (po każdej zmianie protokołu):   cd gateway && uv run python -m proto.vectors
Test tests/test_vectors.py sprawdza, że plik w repozytorium jest aktualny.
"""
import os

from . import crypto
from .cheader import COMMON_DIR
from .constants import ADDR_GATEWAY, POLL_INTERVAL_S, GwFlag, NodeFlag
from . import hop
from .join import build_join_accept, build_join_request
from .messages import Ack, Event, Poll, Status
from .session import Session

OUTPUT = os.path.join(COMMON_DIR, "rg_test_vectors.h")

# RFC 3610, Packet Vector #1: AES-CCM, nonce 13 B, MIC 8 B. Sprawdza sam sprzętowy CCM, bez naszej ramki.
RFC3610_KEY = bytes(range(0xC0, 0xD0))
RFC3610_NONCE = bytes.fromhex("00000003020100A0A1A2A3A4A5")
RFC3610_AAD = bytes(range(0x00, 0x08))
RFC3610_PT = bytes(range(0x08, 0x1F))
RFC3610_CT = bytes.fromhex("588C979A61C663D2F066D0C2C0F989806D5F6B61DAC38417E8D12CFDF926E0")

# RFC 4231, Test Case 2: HMAC-SHA256. Sprawdza sprzętowy HASH.
RFC4231_KEY = b"Jefe"
RFC4231_DATA = b"what do ya want for nothing?"
RFC4231_MAC = bytes.fromhex("5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")

# Scenariusz protokołu: stałe wejścia, więc wynik jest deterministyczny.
K_NODE = bytes(range(16))
NODE = 0x0001
UID = bytes.fromhex("00112233445566778899AABB")
FW_VERSION = 0x0100
NONCE_N = bytes.fromhex("A0A1A2A3A4A5A6A7")
NONCE_G = bytes.fromhex("B0B1B2B3B4B5B6B7")
T_NET = 0x12345678              # czas sieci w JOIN_ACK (pole t_net)
K_HOP = bytes(range(0x40, 0x50))
HOP_SLOTS = (0, 1, 2, 3, 4, 5, 6, 7, 1000, 0x12345, 0xFFFFFFFF, 4294967)

STATUS = Status(poll_fcnt=1, pulse_total=3, last_event_id=1, pending=0, rssi_poll=-61, noise_floor=-112, uptime_s=42)
STATUS_FLAGS = NodeFlag.ARMED | NodeFlag.RESPONSE
STATUS_T = 1.234            # [s] od początku sesji -> t_ms = 1234
EVENT = Event(event_id=1, t_first_ms=800, deltas_ms=(150, 140))
EVENT_FLAGS = NodeFlag.ARMED | NodeFlag.LOCAL_ALARM
EVENT_T = 1.5
POLL_T = 1.0
ACK_T = 1.6


def build():
    """Liczy wszystkie wektory. Zwraca listę (nazwa, wartość) w kolejności zapisu do pliku."""
    join_req = build_join_request(K_NODE, NODE, NONCE_N, UID, FW_VERSION)
    join_ack = build_join_accept(K_NODE, NODE, NONCE_N, NONCE_G, POLL_INTERVAL_S, GwFlag.ARMED | GwFlag.HOP, T_NET)
    hop_slots = b"".join(n.to_bytes(4, "big") for n in HOP_SLOTS)
    hop_channels = bytes(hop.channel(K_HOP, n) for n in HOP_SLOTS)
    k_s, sid = crypto.derive_session(K_NODE, NODE, NONCE_N, NONCE_G)

    gw = Session(k_s, sid, ADDR_GATEWAY, NODE, started_at=0.0)
    node = Session(k_s, sid, NODE, ADDR_GATEWAY, started_at=0.0)
    poll = gw.seal(Poll(), GwFlag.ARMED, now=POLL_T)                        # bramka fcnt 1
    status = node.seal(STATUS, STATUS_FLAGS, now=STATUS_T)                  # węzeł fcnt 1
    event = node.seal(EVENT, EVENT_FLAGS, now=EVENT_T)                      # węzeł fcnt 2
    ack = gw.seal(Ack(acked_fcnt=2, event_id=EVENT.event_id), GwFlag.ARMED, now=ACK_T)   # bramka fcnt 2

    return [
        ("TV_RFC3610_KEY", RFC3610_KEY), ("TV_RFC3610_NONCE", RFC3610_NONCE),
        ("TV_RFC3610_AAD", RFC3610_AAD), ("TV_RFC3610_PT", RFC3610_PT), ("TV_RFC3610_CT", RFC3610_CT),
        ("TV_RFC4231_KEY", RFC4231_KEY), ("TV_RFC4231_DATA", RFC4231_DATA), ("TV_RFC4231_MAC", RFC4231_MAC),
        ("TV_K_NODE", K_NODE), ("TV_UID", UID), ("TV_NONCE_N", NONCE_N), ("TV_NONCE_G", NONCE_G),
        ("TV_JOIN_REQ", join_req), ("TV_JOIN_ACK", join_ack),
        ("TV_K_SESSION", k_s),
        ("TV_POLL", poll), ("TV_STATUS", status), ("TV_EVENT", event), ("TV_ACK", ack),
        ("TV_K_HOP", K_HOP), ("TV_HOP_SLOTS_BE", hop_slots), ("TV_HOP_CHANNELS", hop_channels),
    ], {
        "TV_NODE_ADDR": f"0x{NODE:04X}", "TV_FW_VERSION": f"0x{FW_VERSION:04X}",
        "TV_SID": f"0x{sid:02X}", "TV_POLL_INTERVAL_S": str(POLL_INTERVAL_S),
        "TV_T_NET": f"0x{T_NET:08X}u", "TV_HOP_N": str(len(HOP_SLOTS)),
    }


def render():
    arrays, scalars = build()
    out = [
        "/* Wektory testowe protokołu Roller Guard v1. WYGENEROWANE, NIE EDYTOWAĆ.",
        " * Źródło: gateway/proto/vectors.py, regeneracja: cd gateway && uv run python -m proto.vectors",
        " *",
        " * Scenariusz: węzeł 0x0001 (K_NODE, UID) robi JOIN z nonce_n = TV_NONCE_N, bramka odpowiada",
        " * nonce_g = TV_NONCE_G, flagami ARMED|HOP i czasem sieci TV_T_NET. Potem w sesji (oba zegary od t = 0):",
        " *   t = 1000 ms  bramka -> węzeł  POLL   (fcnt 1, flagi ARMED)",
        " *   t = 1234 ms  węzeł -> bramka  STATUS (fcnt 1, flagi ARMED|RESPONSE)",
        " *   t = 1500 ms  węzeł -> bramka  EVENT  (fcnt 2, 3 impulsy: 800, +150, +140 ms)",
        " *   t = 1600 ms  bramka -> węzeł  ACK    (fcnt 2, potwierdza fcnt 2, event_id 1)",
        " * Skakanie: TV_HOP_CHANNELS[i] = kanał slotu TV_HOP_SLOTS_BE[i] (uint32 BE) dla klucza TV_K_HOP.",
        " * Szczegóły pól: gateway/proto/vectors.py, specyfikacja: docs/02-protokol.md",
        " */",
        "#ifndef RG_TEST_VECTORS_H",
        "#define RG_TEST_VECTORS_H",
        "",
        "#include <stdint.h>",
        "",
    ]
    for name, value in scalars.items():
        out.append(f"#define {name} {value}")
    out.append("")
    for name, data in arrays:
        out.append(f"static const uint8_t {name}[{len(data)}] = {{")
        for i in range(0, len(data), 12):
            out.append("    " + ", ".join(f"0x{b:02X}" for b in data[i:i + 12]) + ",")
        out.append("};")
    out += ["", "#endif /* RG_TEST_VECTORS_H */", ""]
    return "\n".join(out)


def main():
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(render())
    print(f"Zapisano {OUTPUT}")


if __name__ == "__main__":
    main()
