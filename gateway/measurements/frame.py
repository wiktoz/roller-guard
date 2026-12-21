"""Measurement frame (stage 3): type, sequence number, TX power, channel, series + padding to 16 B.

The same layout is built by node/firmware/apps/lab_meas.c. The series number grows from 1 after the
transmitter starts, so `rx.py --plan` can map each series to the next planned distance.
"""
import struct

PADDING = b"BIRC-STAGE3"
HEADER = struct.Struct(">BHbbB")    # > big-endian | B type | H uint16 seq | b int8 power | b int8 channel | B series


def build(params, seq, tx_power, channel, series=0):
    """Build a measurement frame payload of MEAS_FRAME_LEN bytes."""
    payload = HEADER.pack(params["MEAS_FRAME_TYPE"], seq & 0xFFFF, tx_power, channel, series & 0xFF) + PADDING
    return payload[:params["MEAS_FRAME_LEN"]].ljust(params["MEAS_FRAME_LEN"], b"\0")


def parse(params, payload):
    """Return a dict with frame fields, or None if this is not a measurement frame."""
    if len(payload) < HEADER.size or payload[0] != params["MEAS_FRAME_TYPE"]:
        return None
    _, seq, tx_power, channel, series = HEADER.unpack(payload[:HEADER.size])
    return {"seq": seq, "tx_power": tx_power, "channel": channel, "series": series}
