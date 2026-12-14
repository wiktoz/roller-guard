"""Bramka w symulowanym eterze: praca normalna i scenariusze ataków (docs/01-architektura.md, model zagrożeń)."""
from datetime import timedelta

import pytest

from proto.constants import FrameClass
from proto.frame import split
from proto.join import build_join_request
from service.config import Config
from service.gateway import Gateway, iso
from service.registry import NodeEntry
from service.sim import FakeClock, SimAir, SimNode
from service.uplink import MemoryUplink

KEY = bytes(range(16))
HOP_KEY = bytes(range(0x40, 0x50))
UID = bytes.fromhex("00112233445566778899AABB")


class Rig:
    def __init__(self, uid=UID, node_uid=None, loss=0.0, hopping=True, drift=0.0):
        self.clock = FakeClock()
        self.entry = NodeEntry(1, "test", KEY, uid)
        self.node = SimNode(self.entry, self.clock, uid=node_uid or UID, hop_key=HOP_KEY, clock_drift=drift)
        self.air = SimAir(self.clock, [self.node], loss=loss, seed=1)
        self.up = MemoryUplink()
        self.gw = Gateway(Config(hopping=hopping), {1: self.entry}, self.air, self.up, clock=self.clock,
                          wall=self.clock.wall, hop_key=HOP_KEY, sleep=self.clock.advance)

    def run(self, seconds, step=0.05):
        end = self.clock() + seconds
        while self.clock() < end:
            self.gw.step(step)

    @property
    def link(self):
        return self.gw.links[1]

    def events(self):
        return self.up.of("node/0001/event")

    def alarms(self, kind=None):
        return [a for a in self.up.of("alarm") if kind is None or a["kind"] == kind]

    def results(self):
        return self.up.of("cmd/result")

    def command(self, action, cmd_id="c1", age_s=0, arg=0):
        issued = iso(self.clock.wall() - age_s)
        self.up.inbox.append({"v": 1, "cmd_id": cmd_id, "node": "0001", "action": action, "arg": arg,
                              "issued_at": issued})


@pytest.fixture(params=[True, False], ids=["hop", "nohop"])
def rig(request):
    r = Rig(hopping=request.param)
    r.run(3)
    assert r.link.link == "ok" and r.link.current is not None
    return r


def test_join_and_polling(rig):
    rig.run(20)
    statuses = rig.up.of("node/0001/status")
    assert len(statuses) >= 4                       # STATUS na każde POLL co 5 s
    assert statuses[-1]["link"] == "ok"
    assert rig.link.misses == 0 and not rig.alarms()


def test_event_delivered_once_with_absolute_times(rig):
    rig.node.press(3)
    rig.run(1)
    ev = rig.events()
    assert len(ev) == 1
    assert ev[0]["kind"] == "pulses" and len(ev[0]["pulses"]) == 3 and ev[0]["deltas_ms"] == [150, 150]
    assert ev[0]["flags"]["local_alarm"] and not rig.node.queue


def test_lost_ack_gives_retry_but_single_publication(rig):
    rig.air.drop_next_downlink = 1                  # zgubione ACK bramki
    rig.node.press(1)
    rig.run(2)
    assert len(rig.events()) == 1
    assert rig.link.stats["event_duplicate"] == 1   # ponowienie dotarło, ale nie publikujemy go drugi raz
    assert not rig.node.queue


def test_jammed_event_delivered_by_poll_after_jamming(rig):
    rig.air.jam = True
    rig.node.press(2)
    rig.run(2.5)                                    # wszystkie próby spontaniczne zagłuszone (3 ponowienia <= 2,25 s)
    assert not rig.events() and rig.node.queue[0].tries == 4
    rig.air.jam = False
    rig.run(6)                                      # najbliższe POLL odbiera zaległe zdarzenie
    ev = rig.events()
    assert len(ev) == 1 and ev[0]["via_poll"]


def test_long_jamming_raises_supervision_and_jamming_alarms(rig):
    rig.run(5)                                      # bramka uczy się tła
    rig.air.jam = True
    rig.run(20)
    assert rig.alarms("supervision_lost") and rig.alarms("jamming")
    rig.air.jam = False
    rig.run(30)                                     # czujnik robi JOIN ponownie
    assert rig.alarms("supervision_restored") and rig.alarms("jamming_cleared")
    assert rig.link.link == "ok"


def test_replayed_event_frame_is_rejected(rig):
    rig.node.press(1)
    rig.run(1)
    recorded = [f for d, f in rig.air.captured if d == "up"][-1]
    rig.air.inject(recorded)
    rig.run(0.2)
    assert len(rig.events()) == 1 and rig.link.stats["auth_fail"] == 1


def test_rolljam_delayed_frame_is_rejected(rig):
    """Zagłusz i nagraj zdarzenie, odtwórz po minucie: świeży fcnt, ale spóźniony znacznik czasu."""
    rig.air.drop_next_uplink = 1
    rig.node.press(1)
    rig.run(0.01, step=0.01)
    stolen = [f for d, f in rig.air.captured if d == "up"][-1]
    rig.node.powered = False                        # czujnik milknie (atakujący dalej zagłusza)
    rig.run(60)
    rig.air.inject(stolen)
    rig.run(0.2)
    assert not rig.events()
    assert rig.link.stats["auth_fail"] >= 1


def test_bit_flips_rejected_and_auth_alarm(rig):
    rig.node.press(1)
    rig.run(1)
    good = [f for d, f in rig.air.captured if d == "up"][-1]
    for i in (12, 20, 30, 40, 43):
        bad = bytearray(good)
        bad[i] ^= 1
        rig.air.inject(bytes(bad))
        rig.run(0.1)
    assert len(rig.events()) == 1
    assert rig.alarms("auth_failures")


def test_spoofed_join_with_wrong_key(rig):
    forged = build_join_request(bytes(16), 1, bytes(8), UID, 0x0100)
    rig.air.inject(forged)
    rig.run(0.2)
    assert rig.link.pending is None and rig.link.stats["auth_fail"] == 1


def test_replayed_join_does_not_break_link(rig):
    first_join = next(f for d, f in rig.air.captured if d == "up" and split(f)[0].fclass == FrameClass.JOIN_REQ)
    rig.air.inject(first_join)                      # ten sam nonce_n: odrzucony od razu
    rig.run(0.2)
    assert rig.link.pending is None
    rig.gw.links[1].join_nonces.clear()             # bramka po restarcie nie pamięta nonce
    rig.air.inject(first_join)
    rig.run(30)
    assert rig.link.link == "ok" and not rig.alarms("supervision_lost")
    assert rig.link.pending is not None             # sesja z powtórzonego JOIN czeka bez skutków...
    rig.run(35)
    assert rig.link.pending is None                 # ...i wygasa (PENDING_SESSION_TTL_S)
    assert rig.link.link == "ok"


def test_uid_mismatch_alarm():
    r = Rig(node_uid=bytes(12))
    r.run(3)
    assert r.alarms("uid_mismatch") and r.link.current is None


def test_node_reboot_rejoins_quickly(rig):
    rig.node.reboot()
    rig.run(15)
    assert rig.link.link == "ok" and not rig.alarms("supervision_lost")
    assert rig.link.stats["joins"] == 2


def test_commands(rig):
    rig.command("disarm", "c1")
    rig.run(1)
    assert rig.results()[-1] == {"v": 1, "cmd_id": "c1", "status": "done", "detail": "potwierdzona po 1 próbach"}
    assert not rig.node.armed

    rig.command("arm", "c1")                        # powtórzony cmd_id
    rig.command("arm", "c2", age_s=60)              # przeterminowana
    rig.command("selfdestruct", "c3")
    rig.run(0.2)
    assert [r["status"] for r in rig.results()[-3:]] == ["rejected"] * 3
    assert not rig.node.armed

    rig.command("rekey", "c4")
    rig.run(10)
    assert rig.results()[-1]["status"] == "done" and rig.link.stats["joins"] == 2


def test_arm_state_follows_polls(rig):
    rig.link.armed = False
    rig.run(6)
    assert not rig.node.armed


def test_lossy_channel_keeps_working():
    r = Rig(loss=0.2)
    r.run(10)
    for _ in range(10):
        r.node.press(1)
        r.run(4)
    r.run(20)
    assert len(r.events()) == 10                    # każde zdarzenie dokładnie raz
    assert r.link.link == "ok"


# ---------------------------------------------------------------- skakanie po kanałach (rozdz. 8.5)
def test_narrowband_jammer_hopping_keeps_link_and_reports_channel():
    """Zagłuszany jeden kanał (868,3 MHz): ze skakaniem łącze działa, bramka zgłasza zagłuszanie tego kanału."""
    r = Rig(hopping=True)
    r.run(10)
    r.air.jam_channels = {2}
    r.node.press(1)
    r.run(60)
    assert not r.alarms("supervision_lost") and r.link.link == "ok"
    assert len(r.events()) == 1
    jam = r.alarms("jamming")
    assert jam and "868.3" in jam[0]["detail"]
    assert r.gw.noise.jammed_channels() == [2]


def test_narrowband_jammer_without_hopping_cuts_link():
    r = Rig(hopping=False)
    r.run(10)
    r.air.jam_channels = {2}
    r.run(30)
    assert r.alarms("supervision_lost") and r.alarms("jamming")


@pytest.mark.parametrize("drift", [0.009, -0.009])
def test_hopping_survives_clock_drift_and_lost_polls(drift):
    """Zegar węzła 0,9 % za szybki/wolny (jak MSI na sprzęcie), co 15 s giną 2 odpytania z rzędu.
    Bez szacowania tempa błąd rośnie do 135 ms (> margines 100 ms): węzeł słucha na złym kanale."""
    r = Rig(hopping=True, drift=drift)
    r.run(40)
    for _ in range(12):
        r.air.drop_next_downlink = 2
        before = len(r.up.of("node/0001/status"))
        r.run(15)
        assert len(r.up.of("node/0001/status")) - before == 1      # trzecie odpytanie zawsze dochodzi
    assert r.link.stats["joins"] == 1 and not r.alarms()
    assert abs(r.node.net.rate_ppm + drift * 1e6) < 1_000


def test_ack_waits_for_node_to_switch_to_receive(rig):
    """ACK najwcześniej RG_REPLY_DELAY_MS po ramce węzła (na sprzęcie natychmiastowe ACK ginęły)."""
    from proto.constants import REPLY_DELAY_MS
    from proto.messages import Event
    event_times, tx_times = [], []
    on_message, send = rig.gw.on_message, rig.air.send

    def spy_rx(link, s, r, rx):
        if isinstance(r.msg, Event):
            event_times.append(rx.t)
        return on_message(link, s, r, rx)

    def spy_tx(frame):
        tx_times.append(rig.clock())
        return send(frame)
    rig.gw.on_message, rig.air.send = spy_rx, spy_tx
    rig.node.press(1)
    rig.run(1)
    assert len(rig.events()) == 1 and not rig.node.queue and len(event_times) == 1
    event_t = event_times[0]
    ack_t = next(t for t in tx_times if t >= event_t)
    assert ack_t - event_t >= REPLY_DELAY_MS / 1000 - 1e-9


def test_join_burst_copies_are_not_replay_attacks(rig):
    frame = next(f for d, f in rig.air.captured if d == "up" and split(f)[0].fclass == FrameClass.JOIN_REQ)
    rig.node.reboot()
    rig.run(0.2)                                    # nowa seria JOIN_REQ węzła
    copy = next(f for d, f in reversed(rig.air.captured) if d == "up" and split(f)[0].fclass == FrameClass.JOIN_REQ)
    rig.air.inject(copy)                            # druga kopia tej samej serii (inny kanał): pomijana
    rig.run(0.2)
    assert rig.link.stats["join_burst_copy"] >= 1 and not rig.alarms("auth_failure")
    rig.air.inject(frame)                           # stary JOIN_REQ: to już powtórzenie
    rig.run(0.2)
    assert rig.link.stats["join_burst_copy"] >= 1


def test_gateway_transmits_only_inside_slot_window():
    from proto import hop
    from proto.constants import HOP_GUARD_MS, HOP_REPLY_MS, HOP_SLOT_MS
    r = Rig(hopping=True)
    phases = []
    send = r.air.send

    def spy(frame):
        if split(frame)[0].fclass == FrameClass.DATA:
            phases.append(hop.phase(r.gw.net_ms(r.clock())))
        return send(frame)
    r.air.send = spy
    r.run(40)
    r.node.press(3)
    r.run(5)
    assert len(phases) >= 8
    assert all(HOP_GUARD_MS <= p < HOP_SLOT_MS - HOP_GUARD_MS - HOP_REPLY_MS for p in phases)
