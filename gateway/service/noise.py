"""Wykrywanie zagłuszania po stronie bramki (docs/02-protokol.md, 8.4).

Bramka, gdy nie odbiera ramki, co ok. 100 ms mierzy RSSI kanału, na którym akurat słucha.

- Tło: 10. percentyl próbek ze wszystkich kanałów z ostatnich `window` pomiarów (ok. 10 min).
  Kanały leżą w jednym podpaśmie 600 kHz, więc tło jest wspólne. Trwała zmiana otoczenia po kilku
  minutach staje się nowym tłem.
- Zajętość liczona jest osobno dla każdego kanału, w czasie spędzonym na tym kanale (`now` podaje
  wywołujący). Przy skakaniu po kanałach zagłuszacz wąskopasmowy jest widoczny tylko w slotach
  "swojego" kanału; licząc czas przebywania, wykrywamy go tak samo jak bez skakania.
- Alarm `jamming`: poziom wyższy od tła o `margin_db` nieprzerwanie przez ponad `hold_s` (czasu
  przebywania na kanale), bez poprawnej ramki na tym kanale w tym czasie. Ramki trwają ~9 ms.
- W czasie alarmu tło jest zamrożone: długotrwałe zagłuszanie nie staje się "nowym tłem".
- Koniec alarmu kanału: poziom niższy od progu o `hysteresis_db` przez `clear_s`.
  `jamming` zgłaszamy, gdy pierwszy kanał wchodzi w alarm, `jamming_cleared`, gdy ostatni z niego wychodzi.
"""
from collections import deque
from dataclasses import dataclass


@dataclass
class _Channel:
    busy_since: float | None = None
    quiet_since: float | None = None
    jammed: bool = False
    last_rssi: float | None = None


class NoiseMonitor:
    def __init__(self, margin_db=20.0, hold_s=1.0, window=6000, min_samples=20, percentile=0.10,
                 hysteresis_db=5.0, clear_s=2.0, channels=1):
        self.margin, self.hold, self.min_samples, self.pct = margin_db, hold_s, min_samples, percentile
        self.hyst, self.clear_s = hysteresis_db, clear_s
        self.samples = deque(maxlen=window)
        self.baseline = None
        self.channels = [_Channel() for _ in range(channels)]
        self.last_rssi = None
        self._n = 0

    @property
    def jamming(self):
        return any(c.jammed for c in self.channels)

    def jammed_channels(self):
        return [k for k, c in enumerate(self.channels) if c.jammed]

    def _update_baseline(self):
        s = sorted(self.samples)
        self.baseline = s[int(len(s) * self.pct)]

    def sample(self, rssi, now, last_valid_frame_t=None, channel=0):
        """Dodaje próbkę kanału `channel`; `now` i `last_valid_frame_t` to czas przebywania na tym kanale.

        Zwraca 'jamming', 'jamming_cleared' albo None (zmiana stanu całej bramki, nie pojedynczego kanału)."""
        ch = self.channels[channel]
        ch.last_rssi = self.last_rssi = rssi
        if not self.jamming:
            self.samples.append(rssi)
            self._n += 1
            if len(self.samples) >= self.min_samples and (self.baseline is None or self._n % 10 == 0):
                self._update_baseline()
        if self.baseline is None:
            return None

        was = self.jamming
        threshold = self.baseline + self.margin
        if ch.jammed:
            if rssi < threshold - self.hyst:
                ch.quiet_since = ch.quiet_since if ch.quiet_since is not None else now
                if now - ch.quiet_since >= self.clear_s:
                    ch.jammed, ch.busy_since, ch.quiet_since = False, None, None
            else:
                ch.quiet_since = None
        elif rssi <= threshold:
            ch.busy_since = None
        elif ch.busy_since is None or (last_valid_frame_t is not None and last_valid_frame_t > ch.busy_since):
            ch.busy_since = now         # poprawna ramka w tym czasie: kanał działa, to nie zagłuszanie
        elif now - ch.busy_since > self.hold:
            ch.jammed = True

        if self.jamming and not was:
            return "jamming"
        if was and not self.jamming:
            return "jamming_cleared"
        return None
