"""Stage 3 measurement tools: frame format, Grove UART bridge, receiver plan mode."""
import csv
import os
import pty
import sys
import threading
import time

import pytest

from measurements import frame, rx
from radio.sx1276 import (IRQ1_MODE_READY, MODE_TX, REG_DIO_MAPPING1, REG_FIFO,
                          REG_IRQ_FLAGS1, REG_IRQ_FLAGS2, REG_OPMODE, REG_VERSION, load_params)

PARAMS = load_params()


def test_frame_layout_matches_lab_meas():
    """Same bytes as build_meas() in node/firmware/apps/lab_meas.c."""
    b = frame.build(PARAMS, 0x0102, 14, 0, 3)
    assert b == bytes([0xB3, 0x01, 0x02, 14, 0, 3]) + b"BIRC-STAGE"
    assert len(b) == PARAMS["MEAS_FRAME_LEN"]
    assert frame.parse(PARAMS, b) == {"seq": 0x0102, "tx_power": 14, "channel": 0, "series": 3}
    assert frame.parse(PARAMS, bytes([PARAMS["MEAS_JAM_FRAME_TYPE"]]) + bytes(59)) is None


# ------------------------------------------------------------------ Grove UART bridge
class GroveEmulator(threading.Thread):
    """The module's ATmega: 'W' reg|0x80 len data / 'R' reg len -> len bytes, registers in a dict.

    As measured on hardware: an unsolicited 'I' about 2 ms after a FIFO write, and PacketSent only once
    the frame's airtime has passed since TX mode was set. Leaving TX before that cuts the frame."""

    IRQ2_IN_TX = 0x20                       # FifoLevel: frame still being sent
    IRQ2_SENT = 0x48                        # FifoEmpty | PacketSent

    def __init__(self, fd):
        super().__init__(daemon=True)
        self.fd = fd
        self.regs = {REG_VERSION: 0x12, REG_IRQ_FLAGS1: IRQ1_MODE_READY, REG_IRQ_FLAGS2: 0x00}
        self.writes = []                    # (reg, bytes)
        self.fifo_len = 0
        self.tx_start = None
        self.cut_frames = 0                 # TX left before the whole frame was on air

    def airtime(self):
        return (PARAMS["FSK_PREAMBLE_LENGTH"] + 3 + 1 + self.fifo_len + 2) * 8 / PARAMS["FSK_DATARATE"]

    def irq_flags2(self):
        if self.tx_start is None:
            return self.regs[REG_IRQ_FLAGS2]
        return self.IRQ2_SENT if time.monotonic() - self.tx_start >= self.airtime() else self.IRQ2_IN_TX

    def set_opmode(self, mode):
        if self.tx_start is not None and mode != MODE_TX:
            if time.monotonic() - self.tx_start < self.airtime():
                self.cut_frames += 1
            self.tx_start = None
        elif mode == MODE_TX:
            self.tx_start = time.monotonic()

    def _read(self, n):
        out = b""
        while len(out) < n:
            out += os.read(self.fd, n - len(out))
        return out

    def run(self):
        try:
            while True:
                cmd, reg, n = self._read(3)
                if cmd == ord("W"):
                    data = self._read(n)
                    self.writes.append((reg & 0x7F, data))
                    if reg & 0x7F == REG_FIFO:
                        self.fifo_len = data[0]
                        time.sleep(0.002)
                        os.write(self.fd, b"I")
                    elif reg & 0x7F == REG_OPMODE:
                        self.set_opmode(data[-1])
                    if reg & 0x7F not in (REG_FIFO, REG_IRQ_FLAGS1, REG_IRQ_FLAGS2):   # flags: write 1 to clear
                        self.regs[reg & 0x7F] = data[-1]
                elif cmd == ord("R"):
                    value = self.irq_flags2() if reg == REG_IRQ_FLAGS2 else self.regs.get(reg, 0)
                    os.write(self.fd, bytes([value] * n))
        except OSError:
            pass


@pytest.fixture
def grove():
    from radio.grove_uart import GroveSX1276
    master, slave = pty.openpty()
    emu = GroveEmulator(master)
    emu.start()
    radio = GroveSX1276(PARAMS, port=os.ttyname(slave))
    yield radio, emu
    radio.close()
    os.close(slave)
    os.close(master)


def test_grove_init_switches_to_fsk_and_quiets_dio0(grove):
    radio, emu = grove
    radio.read(REG_VERSION)             # writes have no reply: a read waits until the emulator caught up
    opmode = [d[0] for r, d in emu.writes if r == REG_OPMODE]
    assert opmode[:2] == [0x00, 0x00]                   # LoRa -> FSK needs sleep first
    assert emu.writes[-1] == (REG_DIO_MAPPING1, bytes([0x40]))


def test_grove_send_writes_length_and_payload(grove):
    radio, emu = grove
    payload = frame.build(PARAMS, 7, 14, 0, 1)
    emu.writes.clear()
    assert radio.send(payload)
    fifo = [d for r, d in emu.writes if r == REG_FIFO]
    assert fifo == [bytes([len(payload)]) + payload]
    assert (REG_OPMODE, bytes([MODE_TX])) in emu.writes
    assert emu.cut_frames == 0          # the stray 'I' (bit 3 = PacketSent) must not end TX early


def test_grove_sends_a_series_without_cut_frames(grove):
    radio, emu = grove
    for seq in range(5):
        assert radio.send(frame.build(PARAMS, seq, 14, 0, 1))
    assert emu.cut_frames == 0


def test_sniff_reads_a_real_sx1276_packet():
    """On-air bytes after the sync word, Grove module, HackRF capture (2026-12-15): tx.py seq 0, 2 dBm."""
    from measurements import sniff
    air = bytes.fromhex("ef34b859b5a1cd661e0c08b15dbdab176fd279")
    plain = bytes(a ^ b for a, b in zip(air, sniff.pn9(len(air))))
    length, body, crc = plain[0], plain[1:-2], int.from_bytes(plain[-2:], "big")
    assert length == len(body) == PARAMS["MEAS_FRAME_LEN"]
    assert body == frame.build(PARAMS, 0, 2, 0, 1)
    assert crc == sniff.crc_ccitt_sx(plain[:-2])


# ------------------------------------------------------------------ receiver, plan mode
class FakeRadio:
    """Scripted receive() results; None (silence) once the script ends."""

    script = []

    def __init__(self, params):
        self.items = list(FakeRadio.script)

    def start_rx(self): pass
    def restart_rx(self): pass
    def set_channel(self, k): pass
    def rssi(self): return -100.0
    def close(self): pass

    def receive(self, timeout=0.5):
        if self.items:
            return self.items.pop(0)
        time.sleep(0.02)
        return None


def series(s, n, rssi):
    return [(frame.build(PARAMS, i, 14, 0, s), True, rssi) for i in range(n)]


def test_plan_maps_series_to_distances_and_records_a_missing_one(tmp_path, monkeypatch):
    # series 1 at 1 m, series 2 (2 m) lost completely, series 3 at 4 m with one CRC error and one lost frame
    s3 = series(3, 5, -80.0)
    s3[1] = (b"", False, -81.0)
    FakeRadio.script = series(1, 5, -50.0) + s3
    monkeypatch.setattr(rx, "SX1276", FakeRadio)
    monkeypatch.setattr(sys, "argv", ["rx", "--plan", "1,2,4", "--label", "LOS", "--expected", "5",
                                      "--idle", "0.05", "--out", str(tmp_path)])
    rx.main()
    with open(tmp_path / "points.csv") as f:
        rows = list(csv.DictReader(f))
    assert [(r["distance_m"], r["series"], r["received"], r["per"]) for r in rows] == [
        ("1.0", "1", "5", "0.0000"), ("2.0", "2", "0", "1.0000"), ("4.0", "3", "4", "0.2000")]
    assert rows[1]["rssi_mean_dBm"] == ""
    assert rows[2]["crc_errors"] == "1"


def test_plan_continues_after_a_transmitter_reset(tmp_path, monkeypatch):
    # plan 1,2,4: series 9 at 1 m, then the Nucleo is reset and counts from 1: series 1 at 2 m, 2 at 4 m
    FakeRadio.script = series(9, 5, -50.0) + series(1, 5, -60.0) + series(2, 5, -70.0)
    monkeypatch.setattr(rx, "SX1276", FakeRadio)
    monkeypatch.setattr(sys, "argv", ["rx", "--plan", "1,2,4", "--label", "LOS", "--expected", "5",
                                      "--idle", "0.05", "--out", str(tmp_path)])
    rx.main()
    with open(tmp_path / "points.csv") as f:
        rows = list(csv.DictReader(f))
    assert [(r["distance_m"], r["series"], r["received"]) for r in rows] == [
        ("1.0", "9", "5"), ("2.0", "1", "5"), ("4.0", "2", "5")]


def test_jam_point_is_refused_when_the_jammer_is_not_heard(tmp_path, monkeypatch):
    FakeRadio.script = series(1, 5, -30.0)          # useful frames arrive, but every channel is at -100 dBm
    monkeypatch.setattr(rx, "SX1276", FakeRadio)
    monkeypatch.setattr(sys, "argv", ["rx", "--dist", "8", "--label", "J+2", "--scan", "--jam-channel", "+2",
                                      "--expected", "5", "--idle", "0.05", "--out", str(tmp_path)])
    with pytest.raises(SystemExit) as e:
        rx.main()
    assert e.value.code == 2
    assert not (tmp_path / "points.csv").exists()


def test_plan_records_lost_last_points_when_a_later_series_arrives(tmp_path, monkeypatch):
    # plan 1,2,4: series 2 and 3 (2 m, 4 m) lost; series 4 (pressed again near the receiver) closes the plan
    FakeRadio.script = series(1, 5, -50.0) + series(4, 5, -40.0)
    monkeypatch.setattr(rx, "SX1276", FakeRadio)
    monkeypatch.setattr(sys, "argv", ["rx", "--plan", "1,2,4", "--label", "LOS", "--expected", "5",
                                      "--idle", "0.05", "--out", str(tmp_path)])
    rx.main()
    with open(tmp_path / "points.csv") as f:
        rows = list(csv.DictReader(f))
    assert [(r["distance_m"], r["per"]) for r in rows] == [("1.0", "0.0000"), ("2.0", "1.0000"), ("4.0", "1.0000")]
