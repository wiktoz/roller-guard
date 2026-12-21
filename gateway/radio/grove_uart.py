"""SX1276 behind a UART bridge: Seeed "Grove - LoRa Radio 868MHz" (RFM95 + ATmega168).

The module's microcontroller only forwards register access from UART to the radio's SPI
(Seeed library Grove_LoRa_433MHz_and_915MHz_RF, RHUartDriver):

    write:  'W', reg | 0x80, len, data[len]      (no reply)
    read:   'R', reg & 0x7F, len   ->  len bytes

57600 baud, 8N1. The microcontroller also sends unsolicited 'I' bytes: when DIO0 rises (DIO0 is
remapped so that this does not happen during transmission) and, measured on hardware, after every
FIFO write whatever the DIO0 mapping. send() deals with the latter. Everything else above register
access is the same driver as for the RFM95W on SPI (radio/sx1276.py), so frames and FSK settings
are identical.

Throughput is about 5.7 kB/s, so this radio is fine for measurement frames every 500 ms, but too
slow to transmit back to back (the jammer for tasks 3-4 is the Nucleo, lab_meas).
"""
import os
import select
import termios
import time
import tty

from radio.sx1276 import (IRQ2_FIFO_OVERRUN, IRQ2_PACKET_SENT, MODE_SLEEP, MODE_STDBY, MODE_TX, REG_DIO_MAPPING1,
                          REG_FIFO, REG_IRQ_FLAGS2, REG_OPMODE, REG_VERSION, SX1276)

DIO0_QUIET = 0x40           # DIO0 = 01: CrcOk in RX, nothing in TX (00 would be PacketSent -> 'I')
SYNC_BYTES = 3              # RegSyncConfig 0x12 in INIT_REGS (radio/sx1276.py)
TX_START_S = 0.001          # 'W' RegOpMode on the wire (4 B at 57600 b/s) plus PLL and PA ramp-up
IRQ2_LOW_BAT = 0x01         # LowBat: the detector is off (RegLowBat reset value), so never set in a reply


class GroveUart:
    """Register access over the module's UART protocol."""

    def __init__(self, port="/dev/serial0", baud=57600, timeout=0.2):
        speed = getattr(termios, f"B{baud}")
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        self.timeout = timeout
        tty.setraw(self.fd)
        attrs = termios.tcgetattr(self.fd)
        attrs[2] |= termios.CLOCAL | termios.CREAD
        attrs[2] &= ~(termios.CSTOPB | termios.PARENB | getattr(termios, "CRTSCTS", 0))
        attrs[4] = attrs[5] = speed
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def _read_exact(self, n):
        out = b""
        deadline = time.monotonic() + self.timeout
        while len(out) < n:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"Grove UART: got {len(out)} of {n} bytes (module connected? UART enabled?)")
            ready, _, _ = select.select([self.fd], [], [], left)
            if ready:
                out += os.read(self.fd, n - len(out))
        return out

    def write(self, reg, data):
        data = bytes(data)
        os.write(self.fd, bytes([ord("W"), reg | 0x80, len(data)]) + data)

    def read(self, reg, n):
        termios.tcflush(self.fd, termios.TCIFLUSH)         # drop a stray 'I' or a late reply
        os.write(self.fd, bytes([ord("R"), reg & 0x7F, n]))
        return self._read_exact(n)

    def drain(self, quiet=0.005, limit=0.05):
        """Wait until our bytes are out, then drop unsolicited ones until the line is quiet."""
        termios.tcdrain(self.fd)
        end = time.monotonic() + limit
        while time.monotonic() < end and select.select([self.fd], [], [], quiet)[0]:
            os.read(self.fd, 64)

    def close(self):
        os.close(self.fd)


class GroveSX1276(SX1276):
    """SX1276 driver (radio/sx1276.py) over the Grove UART bridge instead of spidev."""

    def __init__(self, params, port="/dev/serial0", baud=57600):
        self.p = params
        self.uart = GroveUart(port, baud)
        self.stuck = 0
        self.preamble_stuck = 0
        version = self.read(REG_VERSION)
        if version != 0x12:
            raise RuntimeError(f"Grove: to nie SX1276 albo brak połączenia (RegVersion = 0x{version:02X})")
        # The module may start in LoRa mode. LongRangeMode changes only in sleep, hence two writes.
        self.write(REG_OPMODE, 0x00)
        time.sleep(0.01)
        self.write(REG_OPMODE, 0x00)
        time.sleep(0.01)
        self.configure_fsk()
        self.write(REG_DIO_MAPPING1, DIO0_QUIET)

    def read(self, reg):
        return self.uart.read(reg, 1)[0]

    def write(self, reg, value):
        self.uart.write(reg, [value & 0xFF])

    def read_burst(self, reg, n):
        return list(self.uart.read(reg, n))

    def write_burst(self, reg, data):
        self.uart.write(reg, data)

    def airtime(self, n):
        """On-air time [s] of an n-byte payload: preamble, sync word, length byte, payload, CRC."""
        return (self.p["FSK_PREAMBLE_LENGTH"] + SYNC_BYTES + 1 + n + 2) * 8 / self.p["FSK_DATARATE"]

    def send(self, payload, timeout=0.5):
        """SX1276.send() adapted to the bridge.

        The module answers a FIFO write with an unsolicited 'I' (0x49). Bit 3 of 0x49 is PacketSent: taken
        for the reply to the first IrqFlags2 poll, it ended the transmission after 1.2 ms of 4.3 ms
        (HackRF capture), so the receiver detected the preamble but never the sync word. Hence the stray
        byte is dropped before TX and polling starts after the frame's airtime. A late 'I' is still
        recognised: it would also carry LowBat (bit 0), which a real reply never has.

        The radio keeps the carrier on from PacketSent until standby arrives over the UART, so each
        burst lasts about 6 ms (4.3 ms frame): 1.2 % of the time with a frame every 500 ms."""
        self.set_mode(MODE_STDBY)
        self.write(REG_IRQ_FLAGS2, IRQ2_FIFO_OVERRUN)
        self.write_burst(REG_FIFO, [len(payload)] + list(payload))
        self.uart.drain()
        self.write(REG_OPMODE, MODE_TX)
        time.sleep(TX_START_S + self.airtime(len(payload)))
        deadline = time.time() + timeout
        while self.read(REG_IRQ_FLAGS2) & (IRQ2_PACKET_SENT | IRQ2_LOW_BAT) != IRQ2_PACKET_SENT:
            if time.time() > deadline:
                self.set_mode(MODE_STDBY)
                return False
        self.set_mode(MODE_STDBY)
        return True

    def close(self):
        try:
            self.set_mode(MODE_SLEEP)
        finally:
            self.uart.close()
