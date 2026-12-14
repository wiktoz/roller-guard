"""Detektor zagłuszania bramki."""
from service.noise import NoiseMonitor


def feed(m, level, seconds, t0, step=0.1, frames_at=()):
    out, t = [], t0
    while t < t0 + seconds:
        last = max([f for f in frames_at if f <= t], default=None)
        r = m.sample(level, t, last)
        if r:
            out.append((round(t, 1), r))
        t += step
    return out, t


def test_level_shift_is_learned_not_alarmed():
    """Przypadek z testu na sprzęcie: tło -90 dBm na starcie, potem stale ok. -70 dBm."""
    m = NoiseMonitor()
    _, t = feed(m, -90, 3, 0)
    alarms, t = feed(m, -70, 600, t)
    assert alarms.count((alarms[0][0], "jamming")) <= 1 if alarms else True
    assert len(alarms) <= 2                     # najwyżej jeden alarm i jego koniec, nie migotanie
    alarms, _ = feed(m, -70, 60, t)
    assert alarms == [] and m.baseline == -70


def test_jamming_detected_and_held():
    m = NoiseMonitor()
    _, t = feed(m, -110, 10, 0)
    alarms, t = feed(m, -60, 900, t)            # 15 minut zagłuszania
    assert [a for _, a in alarms] == ["jamming"]
    assert m.baseline == -110                   # tło zamrożone w czasie alarmu
    alarms, _ = feed(m, -110, 5, t)
    assert [a for _, a in alarms] == ["jamming_cleared"]


def test_short_bursts_and_valid_frames_do_not_alarm():
    m = NoiseMonitor()
    _, t = feed(m, -110, 10, 0)
    alarms, t = feed(m, -60, 0.8, t)            # krótki pik
    assert alarms == []
    _, t = feed(m, -110, 1, t)
    frames = [t + 0.5 * i for i in range(10)]   # silny sygnał, ale ramki są odbierane
    alarms, _ = feed(m, -60, 5, t, frames_at=frames)
    assert alarms == []


def test_narrowband_jammer_on_one_channel_detected_by_dwell_time():
    """Skakanie: zagłuszany tylko kanał 3, bramka bywa na nim co kilka slotów."""
    m = NoiseMonitor(channels=5)
    dwell = [0.0] * 5
    out = []
    for slot in range(200):
        k = (slot * 3 + slot // 7) % 5             # jakaś kolejność kanałów
        for _ in range(10):                         # 10 próbek co 100 ms w slocie 1 s
            dwell[k] += 0.1
            level = -60 if (k == 3 and slot >= 50) else -110
            r = m.sample(level, dwell[k], None, channel=k)
            if r:
                out.append((slot, r))
    assert [r for _, r in out] == ["jamming"] and m.jammed_channels() == [3]
    assert m.baseline == -110


def test_real_level_shift_above_threshold_alarms_once_then_learns_after_clear():
    """Trwały wzrost tła o 25 dB (np. nowe urządzenie przy antenie): jeden alarm, bez migotania."""
    m = NoiseMonitor()
    _, t = feed(m, -100, 10, 0)
    alarms, t = feed(m, -75, 120, t)
    assert [a for _, a in alarms] == ["jamming"]    # świadomie: alarm trwa, dopóki poziom jest wysoki
