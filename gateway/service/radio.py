"""Radio bramki: wspólny interfejs dla modułu RFM95 (SX1276) i symulacji.

    send(frame) -> bool          nadaje i wraca do odbioru
    receive(timeout) -> RxFrame  najbliższa ramka z poprawnym CRC radia albo None
    rssi() -> float              chwilowe RSSI kanału (tło, gdy nikt nie nadaje)
    set_channel(k)               kanał 0..HOP_CHANNELS-1 (proto/hop.py), odbiór trwa dalej na nowym
"""
import logging
import time
from dataclasses import dataclass

from proto.constants import FRAME_LEN

log = logging.getLogger("rg.radio")


@dataclass(frozen=True)
class RxFrame:
    data: bytes
    rssi: float             # [dBm] przy synchronizacji
    t: float                # zegar monotoniczny w chwili odbioru [s]


class DutyCycle:
    """Wiadro żetonów: 1 % czasu nadawania (ETSI EN 300 220, podpasmo 868,0–868,6 MHz)."""

    def __init__(self, ratio=0.01, burst_s=2.0, clock=time.monotonic):
        self.ratio, self.cap, self.clock = ratio, burst_s, clock
        self.budget = burst_s
        self.last = clock()
        self.blocked = 0

    def take(self, airtime_s):
        now = self.clock()
        self.budget = min(self.cap, self.budget + (now - self.last) * self.ratio)
        self.last = now
        if self.budget < airtime_s:
            self.blocked += 1
            return False
        self.budget -= airtime_s
        return True


def airtime_s(params, length):
    """Czas nadawania ramki: preambuła + sync (3 B) + bajt długości + dane + CRC (2 B)."""
    nbytes = params["FSK_PREAMBLE_LENGTH"] + 3 + 1 + length + 2
    return nbytes * 8 / params["FSK_DATARATE"]


class Sx1276Radio:
    """Moduł RFM95 na SPI Raspberry Pi (gateway/radio/sx1276.py), odbiór przez odpytywanie flag."""

    def __init__(self, params, clock=time.monotonic):
        from radio.sx1276 import REG_PAYLOAD_LENGTH, SX1276      # spidev jest tylko na RPi
        self.p = params
        self.clock = clock
        self.dev = SX1276(params)
        self.dev.write(REG_PAYLOAD_LENGTH, FRAME_LEN)    # dłuższe ramki odrzuca już radio
        self.duty = DutyCycle(clock=clock)
        self.crc_errors = 0
        self.rx_restarts = 0             # restarty przez strażnika w rssi()
        self._suspect = False
        self.dev.start_rx()

    def send(self, frame):
        if not self.duty.take(airtime_s(self.p, len(frame))):
            return False
        ok = self.dev.send(frame)
        self.dev.restart_rx()
        return ok

    def receive(self, timeout):
        got = self.dev.receive(timeout)
        if got is None:
            return None
        data, crc_ok, rssi = got
        if not crc_ok:
            self.crc_errors += 1
            log.debug("ramka z błędnym CRC (%d B, rssi %.0f), łącznie %d", len(data), rssi, self.crc_errors)
            return None
        return RxFrame(bytes(data), rssi, self.clock())

    def set_channel(self, k):
        from proto.constants import HOP_RENDEZVOUS
        self.dev.set_channel(k - HOP_RENDEZVOUS)          # sterownik liczy kanały względem RF_FREQUENCY
        self.dev.restart_rx()
        self._suspect = False

    def rssi(self):
        """RSSI kanału + strażnik odbiornika.

        Pomiar jest co ~100 ms, a ramka trwa ~9 ms. Jeśli dwa kolejne pomiary widzą obniżone LNA albo
        odbiór w toku, odbiornik utknął (np. po samej preambule bez ramki) - restart przywraca pełne
        wzmocnienie (SX1276.restart_rx). Wynik pomiaru i tak trafia do detektora zagłuszania: fałszywie
        wysoki odczyt trwa najwyżej ~200 ms, a alarm wymaga 1 s."""
        value = self.dev.rssi()
        suspect = self.dev.lna_gain() != 1 or self.dev.rx_busy()
        if suspect and self._suspect:
            self.dev.restart_rx()
            self.rx_restarts += 1
            suspect = False
        self._suspect = suspect
        return value

    def counters(self):
        """Liczniki odbiornika do statusu bramki: dużo restartów bez ramek = zakłócenia albo zagłuszanie."""
        return {"crc_errors": self.crc_errors, "rx_restarts": self.rx_restarts,
                "frame_stuck": self.dev.stuck, "preamble_stuck": self.dev.preamble_stuck}

    def close(self):
        self.dev.close()
