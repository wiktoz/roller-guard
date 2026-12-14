"""Skakanie po częstotliwościach (docs/02-protokol.md, rozdz. 8.5).

Czas sieci `t_net` [ms, uint32] liczy bramka od swojego startu. Dzieli się na sloty po HOP_SLOT_MS;
w slocie `n` cała sieć pracuje na kanale

    kanał(n) = uint32_be(AES-128_{K_hop}("RGHOP" | n jako uint32 BE | 00 x7)[0:4]) mod HOP_CHANNELS

K_hop to klucz sieci (provisioning jak K_node). Bez niego kolejności kanałów nie da się przewidzieć,
więc zagłuszacz wąskopasmowy trafia średnio w 1 slot na HOP_CHANNELS. Odbiornik SDR obejmujący całe
podpasmo 868,0-868,6 MHz nadal widzi wszystkie ramki: skakanie chroni dostępność, nie poufność.

Kanał k ma częstotliwość RF_FREQUENCY + (k - HOP_RENDEZVOUS) * RF_CHANNEL_SPACING, czyli 868,1..868,5 MHz.
"""
import struct

from . import crypto
from .constants import (HOP_BURST_STEP_MS, HOP_CHANNELS, HOP_GUARD_MS, HOP_JOIN_DELAY_MS, HOP_LABEL,
                        HOP_LABEL_LEN, HOP_MAX_CORR_MS, HOP_MAX_DRIFT_PPM, HOP_RENDEZVOUS, HOP_SLOT_MS, KEY_LEN)

U32 = 0xFFFFFFFF


def channel(k_hop, slot):
    """Kanał slotu `slot` (0..HOP_CHANNELS-1)."""
    if len(k_hop) != KEY_LEN:
        raise ValueError(f"K_hop musi mieć {KEY_LEN} B")
    block = HOP_LABEL + struct.pack(">I", slot & U32) + bytes(16 - HOP_LABEL_LEN - 4)
    return int.from_bytes(crypto.aes_block(k_hop, block)[:4], "big") % HOP_CHANNELS


def slot_of(t_net_ms):
    return (t_net_ms & U32) // HOP_SLOT_MS


def phase(t_net_ms):
    """Pozycja w slocie [ms]."""
    return (t_net_ms & U32) % HOP_SLOT_MS


def tx_delay_ms(t_net_ms, reply_ms=0):
    """Ile poczekać, żeby nadawanie zaczęło się w oknie [GUARD, SLOT - GUARD - reply_ms) slotu.

    `reply_ms` > 0 zostawia czas na odpowiedź w tym samym slocie (bramka po POLL czeka na STATUS)."""
    ph = phase(t_net_ms)
    lo, hi = HOP_GUARD_MS, HOP_SLOT_MS - HOP_GUARD_MS - reply_ms
    if ph < lo:
        return lo - ph
    if ph >= hi:
        return HOP_SLOT_MS - ph + lo
    return 0


def join_burst():
    """Kolejność kanałów serii JOIN_REQ: wszystkie, kanał spotkań na końcu (tam węzeł potem słucha)."""
    return [k for k in range(HOP_CHANNELS) if k != HOP_RENDEZVOUS] + [HOP_RENDEZVOUS]


def join_ack_delay_ms(heard_channel):
    """Bramka: ile po odebraniu kopii JOIN_REQ z kanału `heard_channel` nadać JOIN_ACK.

    Kopie serii startują co HOP_BURST_STEP_MS. Przerwa między nimi jest dłuższa niż strażnik
    odbiornika (20 ms): przy płytkach tuż obok siebie kopia z kanału sąsiedniego przecieka do
    odbiornika i blokuje go do restartu; bez przerwy ginęła kopia na właściwym kanale (test na sprzęcie).
    JOIN_ACK idzie po końcu całej serii, gdy węzeł słucha już na kanale spotkań."""
    burst = join_burst()
    remaining = len(burst) - 1 - burst.index(heard_channel)
    return remaining * HOP_BURST_STEP_MS + HOP_JOIN_DELAY_MS


def frequency(params, k):
    """Częstotliwość kanału k [Hz] dla parametrów radia z common/radio_params.h."""
    return params["RF_FREQUENCY"] + (k - HOP_RENDEZVOUS) * params["RF_CHANNEL_SPACING"]


def _tdiv(a, b):
    """Dzielenie całkowite z obcięciem w stronę zera, jak w C."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def _s32(x):
    return ((x + 0x80000000) & U32) - 0x80000000


class NodeClock:
    """Węzeł: oszacowanie czasu sieci z korektą przesunięcia i tempa zegara (w C: rg_netclock_*).

    Start z pola t_net ramki JOIN_ACK (czas sieci na końcu jej nadawania, czyli w chwili odbioru).
    Każda przyjęta ramka bramki niesie t_ms (zegar sesji bramki, który startuje w chwili t_net
    z JOIN_ACK), więc czas sieci przy jej odbiorze to t_net0 + t_ms + czas nadawania.

    - Przesunięcie: pełna korekta, ale najwyżej HOP_MAX_CORR_MS na ramkę. Ramka opóźniona przez
      atakującego (nadal w oknie 2 s) przesunie zegar najwyżej o tyle.
    - Tempo: zegar RC węzła (MSI) ma błąd rzędu 1 % (na sprzęcie +0,9 %, czyli 45 ms na 5 s). Sama
      korekta przesunięcia wystarczała tylko, gdy każde odpytanie dochodziło. Po 2-3 zgubionych błąd
      przekraczał margines slotu (100 ms), węzeł słuchał na złym kanale i tracił łącze (test 5 h).
      Tempo jest więc szacowane (połowa obserwowanego błędu na ramkę) i ograniczone do HOP_MAX_DRIFT_PPM.
      Błąd większy niż margines slotu poprawia przesunięcie, ale nie zmienia tempa.
    """

    def __init__(self, t_net0, local_ms, max_corr_ms=HOP_MAX_CORR_MS, max_drift_ppm=HOP_MAX_DRIFT_PPM):
        self.t_net0 = t_net0 & U32          # czas sieci na starcie sesji (z JOIN_ACK)
        self.a_net = self.t_net0            # kotwica: czas sieci w chwili a_local
        self.a_local = local_ms
        self.rate_ppm = 0                   # o ile szybciej (+) płynie czas sieci niż zegar węzła
        self.max_corr, self.max_drift = max_corr_ms, max_drift_ppm

    def now(self, local_ms):
        dt = _s32(local_ms - self.a_local)
        return (self.a_net + dt + _tdiv(dt * self.rate_ppm, 1_000_000)) & U32

    def update(self, local_ms, gw_t_ms, airtime_ms):
        """Ramka bramki z t_ms odebrana w chwili local_ms. Zwraca zastosowaną korektę przesunięcia [ms]."""
        pred = self.now(local_ms)
        measured = (self.t_net0 + gw_t_ms + airtime_ms) & U32
        step = max(-self.max_corr, min(self.max_corr, _s32(measured - pred)))
        dt = _s32(local_ms - self.a_local)
        # Tempo tylko z pomiarów wiarygodnych: odstęp >= 1 slot (krótszy = przewaga szumu) i błąd
        # w marginesie slotu (większy = zgubiona synchronizacja albo ramka opóźniona przez atakującego).
        if dt >= HOP_SLOT_MS and abs(step) <= HOP_GUARD_MS:
            rate = self.rate_ppm + _tdiv(step * 1_000_000, 2 * dt)
            self.rate_ppm = max(-self.max_drift, min(self.max_drift, rate))
        self.a_net = (pred + step) & U32
        self.a_local = local_ms
        return step
