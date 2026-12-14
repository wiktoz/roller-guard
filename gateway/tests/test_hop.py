"""Skakanie po kanałach: wyznaczanie kanału, okna nadawania, zegar sieci węzła (proto/hop.py)."""
from collections import Counter

import pytest

from proto import hop
from proto.constants import HOP_CHANNELS, HOP_GUARD_MS, HOP_MAX_CORR_MS, HOP_RENDEZVOUS, HOP_SLOT_MS

K = bytes(range(16))


def test_channel_is_deterministic_and_in_range():
    seq = [hop.channel(K, n) for n in range(200)]
    assert seq == [hop.channel(K, n) for n in range(200)]
    assert set(seq) == set(range(HOP_CHANNELS))


def test_channels_roughly_uniform():
    counts = Counter(hop.channel(K, n) for n in range(5000))
    assert all(abs(c - 1000) < 150 for c in counts.values())


def test_other_key_gives_other_sequence():
    other = bytes(16)
    same = sum(hop.channel(K, n) == hop.channel(other, n) for n in range(500))
    assert same < 160            # przypadkowa zgodność ~1/5


def test_bad_key_length():
    with pytest.raises(ValueError):
        hop.channel(b"short", 1)


def test_join_burst_ends_on_rendezvous_and_covers_all():
    burst = hop.join_burst()
    assert burst[-1] == HOP_RENDEZVOUS and sorted(burst) == list(range(HOP_CHANNELS))


@pytest.mark.parametrize("ph, reply, expected", [
    (0, 0, HOP_GUARD_MS),
    (HOP_GUARD_MS, 0, 0),
    (500, 0, 0),
    (HOP_SLOT_MS - HOP_GUARD_MS - 1, 0, 0),
    (HOP_SLOT_MS - HOP_GUARD_MS, 0, 2 * HOP_GUARD_MS),
    (HOP_SLOT_MS - HOP_GUARD_MS - 50, 100, 150 + HOP_GUARD_MS),
])
def test_tx_delay(ph, reply, expected):
    t = 7 * HOP_SLOT_MS + ph
    assert hop.tx_delay_ms(t, reply) == expected
    start = t + expected
    assert HOP_GUARD_MS <= hop.phase(start) < HOP_SLOT_MS - HOP_GUARD_MS - reply


def test_node_clock_follows_drift_and_limits_correction():
    c = hop.NodeClock(t_net0=50_000, local_ms=1_000, max_corr_ms=HOP_MAX_CORR_MS)
    assert c.now(1_500) == 50_500
    # zegar węzła spieszy się o 1 %: po 5 s lokalnych bramka jest 50 ms "wcześniej"
    step = c.update(local_ms=6_000, gw_t_ms=4_950 - 9, airtime_ms=9)
    assert step == -50 and c.now(6_000) == 54_950
    # ramka opóźniona przez atakującego o 1,5 s: korekta ograniczona
    assert c.rate_ppm == -5_000                     # połowa obserwowanego tempa
    step = c.update(local_ms=7_000, gw_t_ms=5_950 - 1_500, airtime_ms=0)
    assert step == -HOP_MAX_CORR_MS


@pytest.mark.parametrize("drift", [0.009, -0.009, 0.019])
def test_node_clock_survives_lost_polls_after_learning_rate(drift):
    """Zegar węzła 0,9 % za szybki (jak na sprzęcie): po kilku odpytaniach 6 kolejnych może zginąć."""
    t0 = 1_000_000
    c = hop.NodeClock(t_net0=t0, local_ms=0)

    def local(real_ms):
        return int(real_ms * (1 + drift))

    for k in range(1, 9):                           # odpytania co 5 s, wszystkie dochodzą
        c.update(local(5_000 * k), gw_t_ms=5_000 * k - 9, airtime_ms=9)
    real = 5_000 * 8 + 6 * 5_000 + 700             # 6 zgubionych, potem środek slotu
    assert abs(c.now(local(real)) - (t0 + real)) < HOP_GUARD_MS / 2


def test_node_clock_rate_is_bounded():
    c = hop.NodeClock(t_net0=0, local_ms=0)
    for k in range(1, 20):                          # atakujący opóźnia każdą ramkę o kolejne 250 ms
        c.update(local_ms=5_000 * k, gw_t_ms=5_000 * k + 250 * k, airtime_ms=0)
    assert abs(c.rate_ppm) <= 20_000


def test_node_clock_wraps_uint32():
    c = hop.NodeClock(t_net0=0xFFFFFF00, local_ms=0, max_corr_ms=HOP_MAX_CORR_MS)
    assert c.now(0x200) == 0x100
    assert c.update(local_ms=0x200, gw_t_ms=0x200, airtime_ms=0) == 0


def test_join_ack_delay_covers_rest_of_burst():
    from proto.constants import HOP_BURST_STEP_MS, HOP_JOIN_DELAY_MS
    burst = hop.join_burst()
    assert hop.join_ack_delay_ms(burst[-1]) == HOP_JOIN_DELAY_MS
    assert hop.join_ack_delay_ms(burst[0]) == (len(burst) - 1) * HOP_BURST_STEP_MS + HOP_JOIN_DELAY_MS
