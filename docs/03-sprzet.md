# Roller Guard: sprzęt i połączenia

Uruchomienie: [04-uruchomienie.md](04-uruchomienie.md).

## 1. Zestaw

| Element | Rola | Uwagi |
|---------|------|-------|
| Nucleo-U545RE + nakładka PW z RFM95W (SX1276) | czujnik | B1–B3 udają linkę i styk obudowy; zasilanie i konsola przez USB (ST-Link) |
| Raspberry Pi (czarne) + RFM95W na SPI | bramka | adres w sieci laboratoryjnej `192.168.88.253` |
| Laptop | centrala (Docker Compose) | adres widziany z RPi: `192.168.88.254` |
| Raspberry Pi (złote) + Grove LoRa Radio 868 MHz | tylko pomiary łącza (etap 3) | [06-pomiary-lacza.md](06-pomiary-lacza.md) |
| Anteny 868 MHz | | **nie nadawać bez anteny** |

## 2. Czujnik

### 2.1 Radio (SPI1, biblioteka `node/lib/rfm95`)

| RFM95 | STM32 | Uwagi |
|-------|-------|-------|
| SCK / MISO / MOSI | PA5 / PA6 / PA7 | SPI1 |
| NSS | PC9 | |
| RESET | PA11 | |
| DIO0 | PB2 | koniec nadawania / ramka odebrana |
| DIO1 / DIO2 | PB1 / PB15 | |
| DIO3 / DIO4 / DIO5 | PB14 / PB13 / PB8 | |
| przełącznik anteny TX / RX | PB4 / PB5 | **te same piny co LED4 / LED5**, więc firmware nie używa tych diod |

### 2.2 Przyciski i diody (`roller_node`)

| Element | Pin | Znaczenie |
|---------|-----|-----------|
| B1 | PC8 | impuls z linki; 3 impulsy w 2 s przy uzbrojeniu = alarm lokalny |
| B2 | PA2 | styk obudowy: każde naciśnięcie zmienia stan otwarta/zamknięta |
| B3 | PA3 | stan czujnika na konsolę |
| LED1 | PC7 | miga = JOIN, świeci = sesja, krótkie błyski = brak łącza |
| LED2 | PA8 | nadanie ramki |
| LED3 | PB10 | świeci = uzbrojony, miga 5 Hz = alarm lokalny, miga przy IDENTIFY |

Przyciski są odpytywane co 5 ms (filtr drgań 20 ms), bo przerwania tych pinów kolidują z przerwaniami radia.

### 2.3 Konsola

Port ST-Link (na macOS `/dev/cu.usbmodem*`), 115200 8N1. Na starcie czujnik wypisuje UID i wynik samotestu (25 sprawdzeń).

## 3. Bramka

Sterownik `gateway/radio/sx1276.py` używa tylko SPI0 CE0 (`/dev/spidev0.0`). Linie DIO i RESET nie są używane.

| RFM95 | RPi (GPIO / pin) |
|-------|------------------|
| 3V3 | 3,3 V (pin 1) |
| GND | GND (pin 6) |
| SCK | GPIO11 / pin 23 |
| MISO | GPIO9 / pin 21 |
| MOSI | GPIO10 / pin 19 |
| NSS | GPIO8 (CE0) / pin 24 |

Wymagane: `dtparam=spi=on` w `/boot/firmware/config.txt`. Usługa działa na koncie `rg-gw` w grupie `spi` (zakłada je `tools/deploy_gateway.sh`).

## 4. Sieć

| Połączenie | Port | Zabezpieczenie |
|------------|------|----------------|
| bramka → broker (laptop) | 8883/TCP | TLS 1.3, certyfikaty obu stron, ACL |
| przeglądarka → panel | 443/TCP | HTTPS, logowanie |
| laptop → RPi | 22/TCP | SSH |

Bramka sama łączy się z brokerem i poza SSH niczego nie nasłuchuje.

## 5. Parametry radia

| Parametr | Wartość |
|----------|---------|
| Kanały | 868,1–868,5 MHz co 100 kHz; 868,3 MHz to kanał spotkań |
| Skakanie | kanał co 1 s; wyłączenie: `RG_HOPPING=0` na bramce |
| Modulacja | FSK 50 kb/s, dewiacja 25 kHz, pasmo odbiornika 50 kHz |
| Pakiet | preambuła 5 B (`0xAA`), słowo synchronizacji `C1 94 C1`, bajt długości, 44 B ramki, CRC-16, wybielanie |
| Moc | 14 dBm |
| Czas nadawania | ≤ 1 % w podpaśmie 868,0–868,6 MHz, pilnowany po obu stronach |

## 6. Uwagi praktyczne

- **Płytki co najmniej 1–2 m od siebie.** Położone obok siebie odbierają się w nasyceniu (RSSI 0 dBm), a ramki z sąsiednich kanałów przeciekają i blokują odbiornik.
- **Wzmocnienie po silnej ramce.** SX1276 po silnej ramce zostaje mniej czuły, dopóki nie zapisze się `RegLna`. Obie strony robią to po każdej ramce. Bez tego tło pokazywało −65 zamiast −95 dBm.
- **Czujnik po nadaniu nie odbiera od razu.** Dlatego bramka odpowiada najwcześniej po 30 ms.
- **Tło w laboratorium:** ok. −92…−100 dBm na wszystkich kanałach.
