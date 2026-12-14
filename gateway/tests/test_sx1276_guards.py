"""Strażnicy odbiornika w sterowniku SX1276 (radio/sx1276.py, receive), na symulowanych rejestrach.

Scenariusz ze sprzętu: kopia JOIN_REQ z kanału sąsiedniego wyzwala wykrycie preambuły, a słowo
synchronizacji nie przychodzi. Bez strażnika odbiornik czekał w tym stanie i gubił kopię na własnym
kanale, nadaną 40 ms później.
"""
import time

from radio.sx1276 import (IRQ1_PREAMBLE_DETECT, IRQ1_SYNC_MATCH, IRQ2_CRC_OK, IRQ2_PAYLOAD_READY, REG_FIFO,
                          REG_IRQ_FLAGS1, REG_IRQ_FLAGS2, SX1276)

PAYLOAD = bytes(range(44))


class StuckChip(SX1276):
    """Na starcie: preambuła bez synchronizacji (zablokowany). Po restarcie: prawdziwa ramka po 2-10 ms."""

    def __init__(self):                     # bez SPI
        self.stuck = self.preamble_stuck = 0
        self.restart_t = None
        self.delivered = False

    def _dt(self):
        return time.time() - self.restart_t

    def read(self, reg):
        if reg == REG_IRQ_FLAGS1:
            if self.restart_t is None:
                return IRQ1_PREAMBLE_DETECT
            dt = self._dt()
            return 0 if dt < 0.002 else IRQ1_PREAMBLE_DETECT if dt < 0.003 else IRQ1_PREAMBLE_DETECT | IRQ1_SYNC_MATCH
        if reg == REG_IRQ_FLAGS2:
            ready = self.restart_t is not None and not self.delivered and self._dt() >= 0.010
            return IRQ2_PAYLOAD_READY | IRQ2_CRC_OK if ready else 0
        if reg == REG_FIFO:
            return len(PAYLOAD)
        return 0

    def read_burst(self, reg, n):
        self.delivered = True
        return list(PAYLOAD[:n])

    def write(self, reg, value):
        pass

    def rssi(self):
        return -40.0

    def restart_rx(self):
        if not self.delivered:
            self.restart_t = time.time()


def test_preamble_without_sync_is_restarted_and_next_frame_received():
    chip = StuckChip()
    t0 = time.time()
    got = chip.receive(timeout=0.2)
    assert got is not None and got[0] == PAYLOAD and got[1]
    assert chip.preamble_stuck == 1
    assert time.time() - t0 < 0.05                  # strażnik po ~4 ms, ramka 10 ms po restarcie


def test_without_guard_receiver_stays_stuck():
    chip = StuckChip()
    assert chip.receive(timeout=0.05, max_sync_wait_s=None) is None
    assert chip.preamble_stuck == 0
