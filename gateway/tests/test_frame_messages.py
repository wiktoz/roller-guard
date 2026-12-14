"""Nagłówek, walidacja ramki i kodowanie wiadomości."""
import pytest

from proto.constants import FRAME_LEN, NET_ID, Cmd, FrameClass
from proto.frame import FrameError, Header, data_nonce, join_nonce, split
from proto.messages import Ack, Command, Event, MessageError, Poll, Status, Tamper, decode, encode


def frame_with(**fields):
    hdr = Header(**{"fclass": FrameClass.DATA, "src": 1, "dst": 0, "fcnt": 7, "sid": 9, **fields})
    return hdr.pack() + bytes(FRAME_LEN - 12)


def test_header_roundtrip():
    hdr = Header(FrameClass.DATA, src=0x0102, dst=0x0304, fcnt=0x05060708, sid=0x09, ttl=1)
    packed = hdr.pack()
    assert packed.hex() == "125a0102030405060708" + "0901"
    assert Header.unpack(packed) == hdr
    assert hdr.aad() == packed[:11]


@pytest.mark.parametrize("frame, kind", [
    (bytes(43), "length"),
    (bytes(45), "length"),
    (frame_with(net_id=NET_ID ^ 1), "foreign"),
    (frame_with(version=2), "version"),
    (frame_with(fclass=7), "class"),
    (frame_with(ttl=3), "ttl"),
])
def test_split_rejects_before_crypto(frame, kind):
    with pytest.raises(FrameError) as e:
        split(frame)
    assert e.value.kind == kind


def test_nonces_are_13_bytes_and_distinct():
    hdr = Header(FrameClass.DATA, 1, 0, 5, 9)
    assert data_nonce(hdr).hex() == "00010000" + "00000005" + "0209" + "000000"
    req = Header(FrameClass.JOIN_REQ, 1, 0)
    ack = Header(FrameClass.JOIN_ACK, 0, 1)
    nonce = bytes(range(8))
    assert len(join_nonce(req, nonce)) == 13
    assert join_nonce(req, nonce) != join_nonce(ack, nonce)


@pytest.mark.parametrize("msg", [
    Event(5, 1000, (150, 140, 65535, 0, 1)),
    Event(6, 0),
    Event(7, -1500, (10,)),           # impuls sprzed bieżącej sesji
    Tamper(8, False, -42),
    Tamper(7, True, 123456),
    Status(1, 2, 3, 4, -61, -112, 99),
    Ack(10, 5),
    Poll(),
    Command(Cmd.IDENTIFY, 10),
])
def test_message_roundtrip(msg):
    data = encode(msg, flags=0x21, t_ms=0xDEADBEEF)
    assert len(data) == 24
    plain = decode(data)
    assert (plain.msg, plain.flags, plain.t_ms) == (msg, 0x21, 0xDEADBEEF)


def test_event_pulse_times():
    assert Event(1, 800, (150, 140)).pulse_times_ms() == [800, 950, 1090]


def test_event_too_many_pulses():
    with pytest.raises(MessageError):
        encode(Event(1, 0, (1,) * 6), 0, 0)


def test_status_clamps_rssi_to_int8():
    plain = decode(encode(Status(0, 0, 0, 0, -200, 200, 0), 0, 0))
    assert (plain.msg.rssi_poll, plain.msg.noise_floor) == (-128, 127)


@pytest.mark.parametrize("data, why", [
    (bytes([0x7F]) + bytes(23), "nieznany typ"),
    (encode(Poll(), 0, 0)[:-1] + b"\x01", "dopełnienie"),
    (bytes([0x01, 0, 0, 0, 0, 0, 0, 1, 0]) + bytes(15), "liczba impulsów 0"),
    (bytes([0x12, 0, 0, 0, 0, 0, 99, 0]) + bytes(16), "nieznana komenda"),
])
def test_decode_rejects_garbage(data, why):
    with pytest.raises(MessageError):
        decode(data)
