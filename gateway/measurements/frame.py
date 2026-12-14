"""Measurement frame (stage 3): type, sequence number, TX power, channel + padding to 16 B."""
import struct

PADDING = b"BIRC-STAGE3"
HEADER = struct.Struct(">BHbb")     # > big-endian | B uint8 type | H uint16 seq | b int8 power | b int8 channel


def build(params, seq, tx_power, channel):
    """Build a measurement frame payload of MEAS_FRAME_LEN bytes."""
    payload = HEADER.pack(params["MEAS_FRAME_TYPE"], seq & 0xFFFF, tx_power, channel) + PADDING
    return payload[:params["MEAS_FRAME_LEN"]].ljust(params["MEAS_FRAME_LEN"], b"\0")


def parse(params, payload):
    """Return a dict with frame fields, or None if this is not a measurement frame."""
    if len(payload) < HEADER.size or payload[0] != params["MEAS_FRAME_TYPE"]:
        return None
    _, seq, tx_power, channel = HEADER.unpack(payload[:HEADER.size])
    return {"seq": seq, "tx_power": tx_power, "channel": channel}
