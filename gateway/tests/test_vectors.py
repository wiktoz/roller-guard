"""common/rg_test_vectors.h musi odpowiadać aktualnemu kodowi, a wektory muszą dać się otworzyć."""
from proto import crypto, vectors as tv
from proto.constants import ADDR_GATEWAY, GwFlag
from proto.join import open_join_accept, open_join_request
from proto.messages import Ack, Poll
from proto.session import Session


def test_header_file_is_up_to_date():
    with open(tv.OUTPUT, encoding="utf-8") as f:
        assert f.read() == tv.render(), "uruchom: cd gateway && uv run python -m proto.vectors"


def test_vectors_open_correctly():
    arrays, _ = tv.build()
    v = dict(arrays)
    req = open_join_request(tv.K_NODE, v["TV_JOIN_REQ"])
    assert req.uid == tv.UID and req.nonce_n == tv.NONCE_N
    acc = open_join_accept(tv.K_NODE, tv.NODE, tv.NONCE_N, v["TV_JOIN_ACK"])
    assert acc.nonce_g == tv.NONCE_G and acc.flags == GwFlag.ARMED | GwFlag.HOP and acc.t_net == tv.T_NET

    key, sid = crypto.derive_session(tv.K_NODE, tv.NODE, tv.NONCE_N, tv.NONCE_G)
    assert key == v["TV_K_SESSION"]
    node = Session(key, sid, tv.NODE, ADDR_GATEWAY, started_at=0.0)
    gw = Session(key, sid, ADDR_GATEWAY, tv.NODE, started_at=0.0)
    assert node.open(v["TV_POLL"], now=1.0).msg == Poll()
    assert gw.open(v["TV_STATUS"], now=1.3).msg == tv.STATUS
    assert gw.open(v["TV_EVENT"], now=1.5).msg == tv.EVENT
    assert node.open(v["TV_ACK"], now=1.6).msg == Ack(2, 1)
