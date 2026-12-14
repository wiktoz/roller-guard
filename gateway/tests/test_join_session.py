"""Pełna wymiana JOIN + sesja oraz ataki z modelu zagrożeń (docs/01-architektura.md, rozdz. 5)."""
import pytest

from proto import crypto
from proto.constants import ADDR_GATEWAY, FrameClass, GwFlag, NodeFlag
from proto.frame import FrameError
from proto.join import build_join_accept, build_join_request, open_join_accept, open_join_request
from proto.messages import Ack, Event, Poll, Status
from proto.session import ReplayError, Session, SessionMismatch, StaleError

K_NODE = bytes(range(16))
NODE = 0x0001
UID = bytes(range(12))


def handshake(nonce_n=b"N" * 8, nonce_g=b"G" * 8, t0=100.0):
    """JOIN po obu stronach. Zwraca (sesja węzła, sesja bramki)."""
    req_frame = build_join_request(K_NODE, NODE, nonce_n, UID, 0x0100)
    req = open_join_request(K_NODE, req_frame)
    assert (req.node, req.nonce_n, req.uid, req.fw_version) == (NODE, nonce_n, UID, 0x0100)

    ack_frame = build_join_accept(K_NODE, NODE, req.nonce_n, nonce_g, 5, GwFlag.ARMED)
    acc = open_join_accept(K_NODE, NODE, nonce_n, ack_frame)
    assert (acc.nonce_g, acc.poll_interval_s, acc.flags) == (nonce_g, 5, GwFlag.ARMED)

    k_node_side = crypto.derive_session(K_NODE, NODE, nonce_n, acc.nonce_g)
    k_gw_side = crypto.derive_session(K_NODE, NODE, req.nonce_n, nonce_g)
    assert k_node_side == k_gw_side
    key, sid = k_gw_side
    return Session(key, sid, NODE, ADDR_GATEWAY, started_at=t0), Session(key, sid, ADDR_GATEWAY, NODE, started_at=t0)


def test_full_exchange():
    node, gw = handshake()
    poll = gw.seal(Poll(), GwFlag.ARMED, now=101.0)
    rx = node.open(poll, now=101.01)
    assert isinstance(rx.msg, Poll) and rx.flags == GwFlag.ARMED

    status = node.seal(Status(rx.header.fcnt, 0, 0, 0, -60, -110, 1), NodeFlag.RESPONSE, now=101.05)
    rx = gw.open(status, now=101.06)
    assert rx.msg.poll_fcnt == 1 and rx.flags == NodeFlag.RESPONSE

    event = node.seal(Event(1, 500, (100, 100)), NodeFlag.ARMED, now=102.0)
    rx = gw.open(event, now=102.01)
    assert rx.msg.pulse_times_ms() == [500, 600, 700]

    ack = gw.seal(Ack(rx.header.fcnt, rx.msg.event_id), now=102.02)
    assert node.open(ack, now=102.03).msg == Ack(2, 1)


def test_replay_rejected():
    node, gw = handshake()
    frame = node.seal(Poll(), now=101.0)
    gw.open(frame, now=101.0)
    with pytest.raises(ReplayError):
        gw.open(frame, now=101.1)


def test_out_of_order_older_frame_rejected():
    node, gw = handshake()
    old = node.seal(Poll(), now=101.0)
    new = node.seal(Poll(), now=101.1)
    gw.open(new, now=101.1)
    with pytest.raises(ReplayError):
        gw.open(old, now=101.2)


def test_jam_record_replay_later_rejected():
    """RollJam: bramka nigdy nie widziała ramki (zagłuszona), atakujący odtwarza ją po minucie."""
    node, gw = handshake()
    recorded = node.seal(Event(1, 0), now=101.0)
    with pytest.raises(StaleError):
        gw.open(recorded, now=161.0)
    assert gw.rx_fcnt == 0          # odrzucona ramka nie przestawia licznika


def test_frame_from_previous_session_rejected():
    node_old, _ = handshake(nonce_n=b"1" * 8)
    _, gw_new = handshake(nonce_n=b"2" * 8)
    frame = node_old.seal(Poll(), now=101.0)
    with pytest.raises((SessionMismatch, crypto.AuthError)):
        gw_new.open(frame, now=101.0)


@pytest.mark.parametrize("pos", [p for p in range(44) if p != 11])
def test_any_modified_byte_rejected(pos):
    """Każdy bajt poza ttl jest chroniony: zmiana kończy się odrzuceniem."""
    node, gw = handshake()
    frame = bytearray(node.seal(Status(0, 0, 0, 0, 0, 0, 0), now=101.0))
    frame[pos] ^= 0x01
    with pytest.raises((FrameError, SessionMismatch, ReplayError, crypto.AuthError)):
        gw.open(bytes(frame), now=101.0)
    assert gw.rx_fcnt == 0


def test_ttl_is_not_authenticated_but_bounded():
    node, gw = handshake()
    frame = bytearray(node.seal(Poll(), now=101.0))
    frame[11] = 1                   # przekaźnik może zmienić ttl
    gw.open(bytes(frame), now=101.0)
    frame2 = bytearray(node.seal(Poll(), now=101.1))
    frame2[11] = 9
    with pytest.raises(FrameError):
        gw.open(bytes(frame2), now=101.1)


def test_wrong_key_join_rejected():
    frame = build_join_request(bytes(16), NODE, b"N" * 8, UID, 1)
    with pytest.raises(crypto.AuthError):
        open_join_request(K_NODE, frame)


def test_join_accept_for_other_request_rejected():
    """Stary JOIN_ACK (inne nonce_n) nie może ustanowić sesji."""
    ack = build_join_accept(K_NODE, NODE, b"X" * 8, b"G" * 8, 5, 0)
    with pytest.raises(crypto.AuthError):
        open_join_accept(K_NODE, NODE, b"N" * 8, ack)


def test_join_accept_for_other_node_rejected():
    ack = build_join_accept(K_NODE, 0x0002, b"N" * 8, b"G" * 8, 5, 0)
    with pytest.raises(FrameError):
        open_join_accept(K_NODE, NODE, b"N" * 8, ack)


def test_node_cannot_forge_gateway_frames_of_other_session():
    """Węzeł 2 z własnym kluczem nie podszyje się pod bramkę wobec węzła 1."""
    node1, _ = handshake()
    k2, sid2 = crypto.derive_session(bytes([7] * 16), NODE, b"N" * 8, b"G" * 8)
    fake_gw = Session(k2, node1.sid, ADDR_GATEWAY, NODE, started_at=100.0)
    with pytest.raises(crypto.AuthError):
        node1.open(fake_gw.seal(Poll(), now=101.0), now=101.0)


def test_clock_drift_is_tracked():
    """Dryf 50 ppm przez dobę (~4 s) mieści się, bo okno jest liczone względem śledzonego przesunięcia."""
    node, gw = handshake(t0=0.0)
    drift = 50e-6
    for i in range(1, 17281):                     # co 5 s przez 24 h
        t_gw = i * 5.0
        frame = node.seal(Poll(), now=t_gw * (1 + drift))
        gw.open(frame, now=t_gw)
    assert gw.offset_ms > 4000


def test_join_frames_have_fixed_length():
    assert len(build_join_request(K_NODE, NODE, b"N" * 8, UID, 1)) == 44
    assert len(build_join_accept(K_NODE, NODE, b"N" * 8, b"G" * 8, 5, 0)) == 44


def test_join_request_header():
    frame = build_join_request(K_NODE, NODE, b"N" * 8, UID, 1)
    assert frame[0] == (1 << 4) | FrameClass.JOIN_REQ
    assert frame[20:24] != b"\0" * 4            # UID nie leci otwartym tekstem
    assert UID not in frame
