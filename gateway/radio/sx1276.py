"""Sterownik modułu RFM95W (Semtech SX1276) w trybie FSK dla Raspberry Pi.

Konfiguracja identyczna jak w bibliotece rfm95-lib na Nucleo (Semtech LoRaMac-node),
parametry wczytywane z common/radio_params.h.
"""
import os
import re
import time

# ============================================================ stałe układu
FXOSC = 32_000_000            # kwarc modułu: 32 MHz
FSTEP = FXOSC / 2**19         # krok syntezera częstotliwości: ~61,035 Hz

# --- adresy rejestrów (tryb FSK) ---
REG_FIFO           = 0x00
REG_OPMODE         = 0x01
REG_BITRATE_MSB    = 0x02
REG_FDEV_MSB       = 0x04
REG_FRF_MSB        = 0x06
REG_PA_CONFIG      = 0x09
REG_LNA            = 0x0C
REG_RX_CONFIG      = 0x0D
REG_RSSI_CONFIG    = 0x0E
REG_RSSI_VALUE     = 0x11
REG_RX_BW          = 0x12
REG_AFC_BW         = 0x13
REG_AFC_FEI        = 0x1A
REG_PREAMBLE_DETECT = 0x1F
REG_OSC            = 0x24
REG_PREAMBLE_MSB   = 0x25
REG_SYNC_CONFIG    = 0x27
REG_SYNC_VALUE1    = 0x28
REG_PACKET_CONFIG1 = 0x30
REG_PACKET_CONFIG2 = 0x31
REG_PAYLOAD_LENGTH = 0x32
REG_FIFO_THRESH    = 0x35
REG_IMAGE_CAL      = 0x3B
REG_IRQ_FLAGS1     = 0x3E
REG_IRQ_FLAGS2     = 0x3F
REG_DIO_MAPPING1   = 0x40
REG_DIO_MAPPING2   = 0x41
REG_VERSION        = 0x42
REG_PA_DAC         = 0x4D

# --- tryby pracy (RegOpMode, bity 2..0) ---
MODE_SLEEP = 0x00
MODE_STDBY = 0x01
MODE_TX    = 0x03
MODE_RX    = 0x05

# --- flagi ---
IRQ1_MODE_READY       = 0x80
IRQ1_SYNC_MATCH       = 0x01
IRQ2_FIFO_OVERRUN     = 0x10
IRQ2_PACKET_SENT      = 0x08
IRQ2_PAYLOAD_READY    = 0x04
IRQ2_CRC_OK           = 0x02

LNA_DEFAULT = 0x23            # G1 (maksymalne wzmocnienie) + boost HF
IRQ1_PREAMBLE_DETECT  = 0x02

RX_CONFIG_DEFAULT = 0x1E      # AFC auto, AGC auto, start po wykryciu preambuły
RX_CONFIG_RESTART = 0x40      # restart odbiornika (bez czekania na PLL)

# Wartości startowe – tabela RADIO_INIT_REGISTERS_VALUE z sx1276-board.h (rfm95-lib)
INIT_REGS = [
    (REG_LNA,             LNA_DEFAULT),
    (REG_RX_CONFIG,       RX_CONFIG_DEFAULT),
    (REG_RSSI_CONFIG,     0xD2),
    (REG_AFC_FEI,         0x01),
    (REG_PREAMBLE_DETECT, 0xAA),
    (REG_OSC,             0x07),
    (REG_SYNC_CONFIG,     0x12),   # słowo synchronizacji włączone, 3 bajty
    (REG_SYNC_VALUE1,     0xC1),
    (REG_SYNC_VALUE1 + 1, 0x94),
    (REG_SYNC_VALUE1 + 2, 0xC1),
    (REG_PACKET_CONFIG1,  0xD8),   # zmienna długość, wybielanie, CRC, CrcAutoClearOff
    (REG_PACKET_CONFIG2,  0x40),   # tryb pakietowy
    (REG_FIFO_THRESH,     0x8F),
    (REG_IMAGE_CAL,       0x02),
    (REG_DIO_MAPPING1,    0x00),
    (REG_DIO_MAPPING2,    0x30),
]


# ============================================================ parametry z common/
def load_params(path=None):
    """Wczytuje wszystkie '#define NAZWA wartość' z common/radio_params.h."""
    if path is None:
        here = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(here, "..", "..", "common", "radio_params.h")
    params = {}
    with open(path) as f:
        for line in f:
            m = re.match(r"\s*#define\s+(\w+)\s+(\S+)", line)
            if m:
                name, value = m.groups()
                try:
                    params[name] = int(value, 0)      # 0 = sam rozpozna 0x.. albo dziesiętne
                except ValueError:
                    pass                              # np. RADIO_PARAMS_H bez wartości – pomijamy
    return params


def bandwidth_reg(bw_hz):
    """Szerokość pasma -> wartość rejestru RxBw/AfcBw (mantysa + wykładnik)."""
    best = None
    for mant_bits, mant in ((0, 16), (1, 20), (2, 24)):
        for exp in range(1, 8):
            bw = FXOSC / (mant * 2 ** (exp + 2))
            err = abs(bw - bw_hz)
            if best is None or err < best[0]:
                best = (err, (mant_bits << 3) | exp)
    return best[1]


# ============================================================ sterownik
class SX1276:
    def __init__(self, params, bus=0, device=0, speed_hz=1_000_000):
        import spidev                       # tylko na RPi; load_params() działa wszędzie
        self.p = params
        self.spi = spidev.SpiDev()
        self.spi.open(bus, device)
        self.spi.max_speed_hz = speed_hz
        self.spi.mode = 0

        self.stuck = 0                      # restarty odbiornika: ramka bez końca po synchronizacji
        self.preamble_stuck = 0             # restarty odbiornika: preambuła bez słowa synchronizacji
        version = self.read(REG_VERSION)
        if version != 0x12:
            raise RuntimeError(f"To nie SX1276 albo brak połączenia (RegVersion = 0x{version:02X})")
        self.configure_fsk()

    # ---------------------------------------------------------- SPI
    def read(self, reg):
        return self.spi.xfer2([reg & 0x7F, 0x00])[1]

    def write(self, reg, value):
        self.spi.xfer2([reg | 0x80, value & 0xFF])

    def read_burst(self, reg, n):
        return self.spi.xfer2([reg & 0x7F] + [0x00] * n)[1:]

    def write_burst(self, reg, data):
        self.spi.xfer2([reg | 0x80] + list(data))

    # ---------------------------------------------------------- tryby i częstotliwość
    def set_mode(self, mode):
        self.write(REG_OPMODE, mode)
        deadline = time.time() + 0.1
        while not (self.read(REG_IRQ_FLAGS1) & IRQ1_MODE_READY) and time.time() < deadline:
            pass

    def set_frequency(self, f_hz):
        frf = round(f_hz / FSTEP)
        self.write_burst(REG_FRF_MSB, [(frf >> 16) & 0xFF, (frf >> 8) & 0xFF, frf & 0xFF])
        self.frequency = f_hz

    def calibrate_image(self):
        self.write(REG_IMAGE_CAL, self.read(REG_IMAGE_CAL) | 0x40)     # ImageCalStart
        deadline = time.time() + 0.1
        while (self.read(REG_IMAGE_CAL) & 0x20) and time.time() < deadline:   # ImageCalRunning
            pass

    def set_tx_power(self, dbm):
        """Wyjście PA_BOOST (RFM95W): 2..17 dBm."""
        dbm = max(2, min(17, int(dbm)))
        self.write(REG_PA_DAC, 0x84)
        self.write(REG_PA_CONFIG, 0x80 | 0x70 | (dbm - 2))
        self.tx_power = dbm
        return dbm

    def set_channel(self, k):
        """Kanał k względem RF_FREQUENCY: 0, ±1, ±2, ..."""
        self.set_mode(MODE_STDBY)
        self.set_frequency(self.p["RF_FREQUENCY"] + k * self.p["RF_CHANNEL_SPACING"])
        self.channel = k

    # ---------------------------------------------------------- konfiguracja FSK
    def configure_fsk(self):
        p = self.p
        self.set_mode(MODE_SLEEP)                  # modem zmienia się tylko w trybie uśpienia
        for reg, value in INIT_REGS:
            self.write(reg, value)

        bitrate = round(FXOSC / p["FSK_DATARATE"])
        self.write_burst(REG_BITRATE_MSB, [bitrate >> 8, bitrate & 0xFF])

        fdev = round(p["FSK_FDEV"] / FSTEP)
        self.write_burst(REG_FDEV_MSB, [fdev >> 8, fdev & 0xFF])

        self.write(REG_RX_BW, bandwidth_reg(p["FSK_BANDWIDTH"]))
        self.write(REG_AFC_BW, bandwidth_reg(p["FSK_AFC_BANDWIDTH"]))

        pre = p["FSK_PREAMBLE_LENGTH"]
        self.write_burst(REG_PREAMBLE_MSB, [pre >> 8, pre & 0xFF])

        self.write(REG_PAYLOAD_LENGTH, 0xFF)       # maksymalna długość ramki przy odbiorze
        self.set_tx_power(p["TX_OUTPUT_POWER"])

        self.set_mode(MODE_STDBY)
        self.set_frequency(p["RF_FREQUENCY"])
        self.calibrate_image()

    # ---------------------------------------------------------- nadawanie
    def send(self, payload, timeout=0.5):
        self.set_mode(MODE_STDBY)
        # Czyszczenie FIFO (zapis 1 do FifoOverrun): nieodczytana ramka odebrana tuż przed nadaniem
        # skleiłaby się z nadawaną (standby nie czyści FIFO).
        self.write(REG_IRQ_FLAGS2, IRQ2_FIFO_OVERRUN)
        self.write_burst(REG_FIFO, [len(payload)] + list(payload))   # bajt długości + dane
        self.write(REG_OPMODE, MODE_TX)
        deadline = time.time() + timeout
        while not (self.read(REG_IRQ_FLAGS2) & IRQ2_PACKET_SENT):
            if time.time() > deadline:
                self.set_mode(MODE_STDBY)
                return False
        self.set_mode(MODE_STDBY)
        return True

    # ---------------------------------------------------------- odbiór
    def start_rx(self):
        self.write(REG_RX_CONFIG, RX_CONFIG_DEFAULT)
        self.write(REG_OPMODE, MODE_RX)

    def restart_rx(self):
        """Pełny restart odbiornika z przywróceniem pełnego wzmocnienia LNA.

        Automatyczne AGC (tryb FSK) ustawia wzmocnienie LNA przy wykryciu preambuły i nie wraca do G1
        ani przy restarcie bitem RestartRx, ani przy przejściu w standby. Po jednej silnej ramce
        odbiornik zostawał na G6 (RegLna 0xC3), czyli o ~48 dB mniej czuły, a tło pokazywało -65 zamiast
        -95 dBm (fałszywe alarmy zagłuszania w teście na sprzęcie). Zapis RegLna przywraca G1."""
        self.write(REG_OPMODE, MODE_STDBY)
        self.write(REG_LNA, LNA_DEFAULT)
        self.start_rx()

    def lna_gain(self):
        """Bieżące wzmocnienie LNA: 1 = G1 (maksymalne) ... 6 = G6 (minimalne)."""
        return self.read(REG_LNA) >> 5

    def rx_busy(self):
        """Odbiór w toku: wykryta preambuła albo słowo synchronizacji."""
        return bool(self.read(REG_IRQ_FLAGS1) & (IRQ1_SYNC_MATCH | IRQ1_PREAMBLE_DETECT))

    def rssi(self):
        return -self.read(REG_RSSI_VALUE) / 2.0

    def receive(self, timeout=1.0, max_frame_s=0.02, max_sync_wait_s=0.004):
        """Czeka na ramkę. Zwraca (payload, crc_ok, rssi_dBm) albo None po timeout.

        Strażnicy (problemy z testów na sprzęcie, płytki blisko siebie):
        - po słowie synchronizacji ramka musi się skończyć w `max_frame_s`. Przesterowany odbiornik
          potrafił zepsuć bajt długości, a radio czekało wtedy na resztę ramki aż do najbliższego nadawania;
        - po wykryciu preambuły słowo synchronizacji musi przyjść w `max_sync_wait_s` (w prawdziwej
          ramce przychodzi po ~1 ms). Silny sygnał z kanału sąsiedniego (kopie JOIN_REQ co 40 ms)
          wyzwala wykrycie preambuły i zamraża AGC/AFC, a słowa synchronizacji nie ma. Odbiornik czekał
          wtedy bez końca (rejestr RxTimeout nie jest używany), aż do strażnika w Sx1276Radio.rssi()
          po 100-200 ms, i gubił kopię na własnym kanale. None wyłącza tego strażnika.
        """
        deadline = time.time() + timeout
        rssi = None
        sync_t = None
        pre_t = None
        while time.time() < deadline:
            flags1 = self.read(REG_IRQ_FLAGS1)
            # 0) preambuła bez słowa synchronizacji: odbiornik zamrożony na cudzym sygnale
            if max_sync_wait_s is not None and flags1 & IRQ1_PREAMBLE_DETECT and not flags1 & IRQ1_SYNC_MATCH:
                if pre_t is None:
                    pre_t = time.time()
                elif time.time() - pre_t > max_sync_wait_s:
                    self.preamble_stuck += 1
                    self.restart_rx()
                    pre_t = None
                    continue
            else:
                pre_t = None
            # 1) wykryto słowo synchronizacji -> ramka właśnie wpada, mierzymy RSSI
            if flags1 & IRQ1_SYNC_MATCH:
                if sync_t is None:
                    sync_t = time.time()
                    rssi = self.rssi()
                elif time.time() - sync_t > max_frame_s:
                    self.stuck += 1
                    self.restart_rx()
                    sync_t, rssi = None, None
                    continue
            flags2 = self.read(REG_IRQ_FLAGS2)
            # 2) cała ramka w FIFO
            if flags2 & IRQ2_PAYLOAD_READY:
                crc_ok = bool(flags2 & IRQ2_CRC_OK)
                length = self.read(REG_FIFO)
                payload = bytes(self.read_burst(REG_FIFO, length)) if 0 < length <= 64 else b""
                if rssi is None:
                    rssi = self.rssi()
                self.restart_rx()
                return payload, crc_ok, rssi
            # 3) przepełnienie FIFO -> zaczynamy od nowa
            if flags2 & IRQ2_FIFO_OVERRUN:
                self.write(REG_IRQ_FLAGS2, IRQ2_FIFO_OVERRUN)
                self.restart_rx()
                sync_t, rssi = None, None
            if sync_t is None:
                time.sleep(0.0002)              # poza ramką oddajemy procesor
        return None

    def close(self):
        try:
            self.set_mode(MODE_SLEEP)
        finally:
            self.spi.close()