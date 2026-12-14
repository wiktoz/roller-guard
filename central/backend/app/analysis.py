"""Analiza impulsów z linki rolety w centrali (wymaganie W2).

Klasyczny czujnik ma jedną regułę lokalną: RG_PULSE_ALARM_COUNT (3) impulsy w 2 s. Czujnik
Roller Guard ma ją nadal (flaga LOCAL_ALARM), ale centrala widzi pełną historię i wykrywa też:
  - powolne podnoszenie: co najmniej SLOW_COUNT impulsów w SLOW_WINDOW_S, nawet jeśli atakujący
    rozkłada je tak, żeby nigdy nie było 3 w 2 s (obejście reguły lokalnej),
  - szybki ruch: FAST_COUNT impulsów w FAST_WINDOW_S, łącznie z impulsami z kilku zdarzeń.
Pojedynczy impuls (drganie, wiatr) nie jest alarmem, tylko trafia do historii.
"""
from dataclasses import dataclass

FAST_WINDOW_S = 2.0
FAST_COUNT = 3
SLOW_WINDOW_S = 60.0
SLOW_COUNT = 6
HISTORY_S = 120.0           # ile historii impulsów węzła potrzebuje analiza


@dataclass(frozen=True)
class Verdict:
    kind: str               # "" = brak alarmu, intrusion_fast | intrusion_slow
    detail: str

    @property
    def alarm(self):
        return bool(self.kind)


def _max_in_window(times, window, must_include):
    """Największa liczba impulsów w oknie długości `window`, które zawiera któryś z `must_include`."""
    best = 0
    for t_new in must_include:
        for start in times:
            if start <= t_new <= start + window:
                best = max(best, sum(1 for t in times if start <= t <= start + window))
    return best


def analyze(history, new, armed):
    """history: czasy impulsów węzła z ostatnich HISTORY_S [s epoki], bez nowych; new: czasy nowych."""
    times = sorted(list(history) + list(new))
    fast = _max_in_window(times, FAST_WINDOW_S, new)
    slow = _max_in_window(times, SLOW_WINDOW_S, new)
    if fast >= FAST_COUNT:
        v = Verdict("intrusion_fast", f"{fast} impulsów w {FAST_WINDOW_S:.0f} s: szybkie podnoszenie rolety")
    elif slow >= SLOW_COUNT:
        v = Verdict("intrusion_slow", f"{slow} impulsów w {SLOW_WINDOW_S:.0f} s: powolne podnoszenie rolety")
    else:
        return Verdict("", f"{len(new)} impuls(y), {slow} w ostatniej minucie: bez alarmu")
    if not armed:
        return Verdict("", v.detail + " (system rozbrojony)")
    return v
