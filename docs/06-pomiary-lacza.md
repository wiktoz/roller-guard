# Etap 3: pomiary łącza radiowego

Procedura pomiarów do zadań z karty „Badanie łącza radiowego”. Wyniki: `measurements/` (dziennik: `measurements/dziennik-pomiarow.md`), sprawozdanie: `sprawozdanie/badanie-lacza.md`.

1. LOS: model potęgowy RSSI(d) i największa odległość z poprawnym odbiorem.
2. NLOS: to samo przez ściany i stropy.
3. Zakłócenia z kanału sąsiedniego, nadajnik i odbiornik blisko: najmniejsza odległość zakłócacza dla ±1 i ±2 kanałów.
4. To samo, nadajnik i odbiornik daleko.

Wszystkie radia pracują jak system: FSK 50 kb/s, dewiacja ±25 kHz, 14 dBm, kanał 0 = 868,3 MHz, kanały co 100 kHz (±1 = 868,2 / 868,4 MHz, ±2 = 868,1 / 868,5 MHz).

## Sprzęt

| Rola | Sprzęt | Program |
|---|---|---|
| odbiornik | bramka: czarne RPi + RFM95W | `gateway/measurements/rx.py` |
| nadajnik, zad. 1–2 | Nucleo na powerbanku | `lab_meas`, przycisk B1 |
| sygnał użyteczny, zad. 3–4 | złote RPi + Grove LoRa Radio 868 MHz (UART) | `gateway/measurements/tx.py --grove` |
| zakłócacz, zad. 3–4 | Nucleo na powerbanku | `lab_meas`, przycisk B2 |
| kontrola kanału | HackRF z anteną MikroTik, **tylko odbiór** | `hackrf_transfer` + `gateway/measurements/sniff.py` |

Moduł Grove ma radio za mostkiem UART (57600 b/s): wystarcza na ramkę co 500 ms, ale nie na nadawanie ramka za ramką. Dlatego zakłócaczem jest Nucleo.

`lab_meas`:

| Przycisk | Działanie |
|---|---|
| B1 | seria 100 ramek co 500 ms (50 s) na kanale 0; numer serii rośnie od 1 po resecie |
| B2 | zakłócacz włącz/wyłącz: ramki 60 B jedna za drugą na kanale sąsiednim |
| B3 | kanał zakłócacza +1 → +2 → −1 → −2 |

Przycisk B3 na naszej płytce łapał podwójnie, więc kanał zakłócacza najpewniej ustawić przy kompilacji:

```bash
cd node/firmware
cmake --preset Debug -DJAM_CHANNEL=1          # albo -1, 2, -2; bez tej opcji kanał zmienia B3
cmake --build build/Debug --target lab_meas
probe-rs download --chip STM32U545RE build/Debug/lab_meas.elf
```

## Przygotowanie

1. **Złote RPi:** włącz UART bez konsoli (`sudo raspi-config nonint do_serial_cons 1 && sudo raspi-config nonint do_serial_hw 0`, restart), podłącz Grove (TX → GPIO15, RX → GPIO14, 3,3 V, GND), zainstaluj uv i dodaj klucz SSH (`ssh-copy-id -i secrets/ssh/rpi_ed25519.pub birc@<adres>`).
2. **Laptop:**
   ```bash
   export RX=birc@192.168.88.253 TX=birc@192.168.88.248   # adresy z DHCP mogą się zmienić
   tools/stage3.sh deploy        # kod do ~/rg-meas na obu RPi
   tools/stage3.sh grove-check   # "Grove OK: SX1276 w trybie FSK, 868.300 MHz"
   tools/stage3.sh rx-stop       # usługa bramki oddaje radio (sudo)
   ```
3. Anteny pionowo, radia ok. 1 m nad podłogą, płytki co najmniej 1 m od siebie. Notuj miejsce i przeszkody.

## Zadania 1–2: LOS i NLOS

1. Bramka stoi w miejscu, Nucleo przenosisz po trasie.
2. Na laptopie podaj odległości:
   ```bash
   tools/stage3.sh plan LOS 1,1.5,2,3,4,6,8,9,11,16
   ```
   Odbiornik działa na bramce w tle, laptop można odłączyć. `tools/stage3.sh log LOS` pokazuje podgląd, a `tools/stage3.sh stop` przerywa i zapisuje bieżący punkt.
3. Zresetuj Nucleo, żeby serie liczyły się od 1.
4. Na każdej odległości naciśnij B1 i poczekaj 50 s, aż LED1 zgaśnie. N-ta seria to n-ta odległość.
5. Seria, która nie dotarła, zapisuje się z PER 100 %, gdy przyjdzie następna. Jeśli ostatnie punkty są poza zasięgiem, naciśnij B1 jeszcze raz blisko bramki: ta seria zamyka plan.
6. NLOS tak samo (`tools/stage3.sh plan NLOS ...`), z zapisem przeszkód dla każdego punktu.

## Zadania 3–4: zakłócenia

1. Złote RPi (sygnał użyteczny) stoi blisko bramki: ok. 1,5 m w zad. 3. W zad. 4 słaby sygnał uzyskano mocą 2 dBm (`TXPOWER=2`), bo kabel nie pozwalał odsunąć RPi dalej.
2. Zakłócacz (Nucleo) stawiasz w kolejnych odległościach od **odbiornika**.
3. Jeden punkt:
   1. Włącz zakłócacz (B2).
   2. Sprawdź kanał HackRF-em:
      ```bash
      hackrf_transfer -r f -f 868e6 -s 2e6 -a 0 -l 16 -g 16 -n 1000000
      uv run gateway/measurements/sniff.py f --center 868.0
      ```
   3. `tools/stage3.sh jam J+1 4 J_blisko "TX-RX 1,5 m"` (etykieta `J±k`, odległość zakłócacza, katalog, notatka). Skrypt odlicza 30 s, mierzy moc na kanałach i odrzuca punkt, jeśli zakłócacza nie słychać.
   4. Po serii (50 ramek, 25 s) wyłącz zakłócacz (B2).

Zakłócacz nadaje ciągle i łamie limit 1 % czasu nadawania: włączaj go tylko na czas punktu. HackRF tylko odbiera: przez antenę MikroTik nie wolno nim nadawać.

## Analiza i powrót do systemu

```bash
tools/stage3.sh fetch
uv run gateway/measurements/analyze.py --los measurements/LOS --nlos measurements/NLOS,measurements/NLOS_daleko \
    --out sprawozdanie/wyniki
tools/stage3.sh rx-start        # usługa bramki z powrotem (sudo)
```

`analyze.py` liczy model (P_r(d0), n, σ), P_min (najniższe RSSI z PER ≤ 10 %) i d_max, wypisuje wiersze tabel i rysuje `rssi-odleglosc.svg`. Opcje `--jam-near` i `--jam-far` liczą d_min i C/I dla zakłóceń.

Na koniec wgraj z powrotem `roller_node` ([04-uruchomienie.md](04-uruchomienie.md), rozdz. 5).
