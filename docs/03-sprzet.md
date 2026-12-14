# Roller Guard: sprzęt i połączenia

> Co jest czym, jak jest połączone i na co uważać przy pracy z radiem. Uruchomienie: [04-uruchomienie.md](04-uruchomienie.md).

## 1. Zestaw

| Element | Rola | Uwagi |
|---------|------|-------|
| Nucleo-U545RE (STM32U545RET6) + shield PW z modułem RFM95W (SX1276) | czujnik linkowy rolety | przyciski B1–B3 symulują linkę i styk obudowy, zasilanie i konsola z USB (ST-Link) |
| Raspberry Pi (czarne) + RFM95W na SPI | bramka radiowa | Debian 13 (trixie), aarch64, Python 3.13, adres w sieci laboratoryjnej `192.168.88.253` |
| Laptop (macOS/Linux) | centrala: broker MQTT, backend, panel (Docker Compose) | adres widziany z RPi: `192.168.88.254` |
| 2 anteny 868 MHz | | **nie nadawać bez anteny** (ryzyko uszkodzenia wzmacniacza) |

Złote Raspberry Pi z drugim modułem nie jest używane w tej wersji. Może dojść jako drugi czujnik ([01-architektura.md](01-architektura.md), rozdz. 7).

## 2. Czujnik: Nucleo-U545RE + shield

### 2.1 Radio (SPI1, biblioteka `node/lib/rfm95`, plik `Radio/board.h`)

| Sygnał RFM95 | Pin STM32 | Uwagi |
|--------------|-----------|-------|
| SCK | PA5 | SPI1 |
| MISO | PA6 | SPI1 |
| MOSI | PA7 | SPI1 |
| NSS | PC9 | |
| RESET | PA11 | |
| DIO0 | PB2 | przerwanie: koniec nadawania / ramka w FIFO |
| DIO1 | PB1 | |
| DIO2 | PB15 | wykrycie słowa synchronizacji |
| DIO3 / DIO4 / DIO5 | PB14 / PB13 / PB8 | |
| przełącznik anteny TX / RX | PB4 / PB5 | **te same piny co LED4 / LED5**, dlatego firmware nie używa tych diod |

### 2.2 Przyciski i diody

| Element | Pin | Znaczenie w firmware `roller_node` |
|---------|-----|------------------------------------|
| B1 | PC8 | impuls z linki (ruch rolety). 3 impulsy w 2 s przy uzbrojeniu = alarm lokalny |
| B2 | PA2 | styk sabotażowy obudowy: każde naciśnięcie zmienia stan otwarta/zamknięta (zdarzenie TAMPER) |
| B3 | PA3 | wypisuje stan czujnika na konsolę (sesja, kanał, liczniki radia, odrzucone ramki według przyczyny) |
| LED1 | PC7 | łącze: miga = JOIN w toku, świeci = sesja, krótkie błyski = brak łącza |
| LED2 | PA8 | błysk przy każdym nadaniu |
| LED3 | PB10 | świeci = uzbrojony, miga 5 Hz = alarm lokalny, miganie przy komendzie IDENTIFY |

Przyciski są odpytywane co 5 ms (filtr drgań 20 ms), a nie obsługiwane przerwaniami. Linie EXTI tych pinów kolidują z przerwaniami DIO radia.

### 2.3 Konsola

Port szeregowy ST-Link (VCP), na macOS `/dev/cu.usbmodem*`, 115200 8N1. Przy starcie czujnik wypisuje UID mikrokontrolera i wynik samotestu kryptografii (25 sprawdzeń, w tym wektory zgodności z bramką).

## 3. Bramka: Raspberry Pi + RFM95

Sterownik `gateway/radio/sx1276.py` używa tylko magistrali SPI0, chip select CE0 (`/dev/spidev0.0`). Stan radia odczytuje przez SPI, z rejestrów flag. Linie DIO i RESET modułu nie są przez oprogramowanie używane.

| Sygnał RFM95 | RPi (GPIO / pin złącza) |
|--------------|-------------------------|
| 3V3 | 3,3 V (pin 1 lub 17) |
| GND | GND (np. pin 6) |
| SCK | GPIO11 / pin 23 |
| MISO | GPIO9 / pin 21 |
| MOSI | GPIO10 / pin 19 |
| NSS | GPIO8 (CE0) / pin 24 |

Wymagania systemowe: `dtparam=spi=on` w `/boot/firmware/config.txt` (jest), urządzenie `/dev/spidev0.0` z grupą `spi`. Usługa bramki działa na koncie `rg-gw` w grupie `spi` (instaluje je `tools/deploy_gateway.sh`).

## 4. Sieć

| Połączenie | Port | Zabezpieczenie |
|------------|------|----------------|
| bramka → broker MQTT (laptop) | 8883/TCP | TLS 1.3, certyfikaty obu stron z CA projektu, ACL według CN |
| przeglądarka → panel (laptop) | 443/TCP | HTTPS (certyfikat z CA projektu), logowanie |
| laptop → RPi | 22/TCP | SSH (przed przekazaniem: tylko klucze, zmienione hasło) |

Bramka nie nasłuchuje na żadnym porcie poza SSH: tylko sama łączy się z brokerem.

## 5. Parametry radia

| Parametr | Wartość | Źródło |
|----------|---------|--------|
| Kanały | 868,1 / 868,2 / 868,3 / 868,4 / 868,5 MHz. 868,3 MHz to kanał spotkań (JOIN_ACK, praca bez skakania) | `common/rg_protocol.h`, `common/radio_params.h` |
| Skakanie | kanał co 1 s według AES(`K_hop`, nr slotu). Wyłączenie: `RG_HOPPING=0` na bramce | [02-protokol.md](02-protokol.md) rozdz. 8.5 |
| Modulacja | FSK 50 kb/s, dewiacja 25 kHz, pasmo odbiornika 50 kHz (jednostronne) | `common/radio_params.h` |
| Pakiet | preambuła 5 B (0xAA…), słowo synchronizacji `C1 94 C1`, bajt długości, 44 B ramki, CRC-16 (CCITT), wybielanie | `gateway/radio/sx1276.py` (`INIT_REGS`) |
| Moc | 14 dBm (PA_BOOST) | |
| Cykl pracy | ≤ 1 % w podpaśmie 868,0–868,6 MHz, pilnowany po obu stronach | |

## 6. Uwagi z testów na sprzęcie

- **Odległość między płytkami: co najmniej 1–2 m.** Płytki położone obok siebie odbierają się z poziomem 0 dBm, czyli w nasyceniu. Skutki, które widzieliśmy:
  - kopia ramki z kanału sąsiedniego przecieka do odbiornika i blokuje go na kilkanaście ms (dlatego kopie JOIN_REQ idą co 40 ms);
  - RSSI w logach jest zawsze 0 i nic nie mówi o łączu.
- **Wzmocnienie LNA po silnej ramce.** Automatyczne AGC układu SX1276 zostawia po silnej ramce minimalne wzmocnienie aż do zapisu rejestru `RegLna`. Obie strony restartują więc odbiornik z zapisem `RegLna` ([02-protokol.md](02-protokol.md) rozdz. 8.4). Bez tego tło pokazywało −65 zamiast −95 dBm i bramka zgłaszała fałszywe zagłuszanie.
- **Biblioteka rfm95 po nadaniu.** Przejście w standby tuż po nadaniu gubiło odpowiedź bramki przychodzącą ok. 40 ms później. Po nadaniu firmware wraca do odbioru samym `Radio.Rx(0)`, bez standby (komentarz w `modules/rg_radio.c`).
- **Czujnik po nadaniu nie odbiera od razu.** Odpowiedź bramki wysłana kilka ms po ramce czujnika zwykle ginie. Pomiar: JOIN_ACK po 2 ms dochodził w 7 z 11 prób, po 30 ms w 8 z 8. ACK zdarzeń wysyłane natychmiast ginęły prawie wszystkie. Dlatego bramka odpowiada najwcześniej po `RG_REPLY_DELAY_MS` (30 ms).
- **Strażnik preambuły w bramce.** Kopia JOIN_REQ z kanału sąsiedniego wyzwala w odbiorniku bramki wykrycie preambuły bez słowa synchronizacji, a odbiornik czeka wtedy bez końca. Bez strażnika (restart po 4 ms) bramka na kanale 1 nie odebrała żadnej z 27 serii JOIN_REQ, ze strażnikiem odebrała wszystkie ([05-testy.md](05-testy.md), rozdz. 6).
- Tło w laboratorium: ok. −92…−100 dBm na wszystkich pięciu kanałach.
