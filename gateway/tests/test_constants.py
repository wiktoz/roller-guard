"""Stałe w Pythonie muszą być identyczne jak w common/rg_protocol.h (firmware)."""
from enum import Enum

from proto import constants as c
from proto.cheader import common_header

ENUM_PREFIX = {c.FrameClass: "RG_CLASS_", c.MsgType: "RG_MSG_", c.Cmd: "RG_CMD_",
               c.NodeFlag: "RG_NF_", c.GwFlag: "RG_GF_"}


def python_constants():
    """Wszystkie stałe z proto.constants pod nazwami, jakie mają w nagłówku C."""
    out = {}
    for name, value in vars(c).items():
        if name.isupper() and isinstance(value, (int, bytes)) and not isinstance(value, Enum):
            out["RG_" + name] = value
    for enum, prefix in ENUM_PREFIX.items():
        for member in enum:
            out[prefix + member.name] = member.value
    return out


def test_python_matches_c_header():
    header = {k: v for k, v in common_header("rg_protocol.h").items() if k != "RG_PROTOCOL_H"}
    assert python_constants() == header


def test_frame_layout_adds_up():
    assert c.HDR_LEN + c.PAYLOAD_LEN + c.MIC_LEN == c.FRAME_LEN
    assert c.AAD_LEN == c.HDR_LEN - 1
    assert c.KDF_LABEL_LEN == len(c.KDF_LABEL)
