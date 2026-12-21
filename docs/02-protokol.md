# Roller Guard: protokół (wersja 1)

Specyfikacja wspólna dla czujnika (C, `node/firmware`) i bramki (Python, `gateway/proto`). Stałe `RG_*` są w [common/rg_protocol.h](../common/rg_protocol.h), parametry radia w [common/radio_params.h](../common/radio_params.h). Zgodność obu implementacji sprawdzają wektory testowe [common/rg_test_vectors.h](../common/rg_test_vectors.h). Uzasadnienie decyzji: [01-architektura.md](01-architektura.md).

## 1. Konwencje

- Liczby wielobajtowe: **big-endian**. `‖` oznacza sklejenie bajtów.
- Pola zarezerwowane i dopełnienie mają wartość zero. **Ramka z niezerowym dopełnieniem jest odrzucana.**

## 2. Warstwa fizyczna

| Parametr | Wartość |
|----------|---------|
| Kanały | 868,1 / 868,2 / **868,3** / 868,4 / 868,5 MHz (co 100 kHz). 868,3 MHz to kanał spotkań. Wybór kanału: rozdz. 8.5 |
| Modulacja | FSK, 50 kb/s, dewiacja 25 kHz, pasmo odbiornika 50 kHz |
| Moc | 14 dBm |
| Pakiet | preambuła 5 B, słowo synchronizacji 3 B, bajt długości, CRC-16, wybielanie |

Ramka ma zawsze `RG_FRAME_LEN` = 44 B. Pakiet o innej długości jest odrzucany. CRC-16 tylko odsiewa przekłamania: **nie jest zabezpieczeniem**, integralność daje MIC.

## 3. Adresy

| Adres | Znaczenie |
|-------|-----------|
| `0x0000` | bramka |
| `0x0001`–`0xFFFE` | czujniki (nadawane przez `tools/provision_node.py`) |
| `0xFFFF` | zarezerwowany |

`net_id` = `0x5A` odróżnia naszą instalację. Ramki z innym `net_id` są odrzucane bez dalszej analizy.

## 4. Ramka

```
 0        1        2        4        6               10       11       12                       36               44
 +--------+--------+--------+--------+----------------+--------+--------+------------------------+----------------+
 |ver|cls | net_id |  src   |  dst   |      fcnt      |  sid   |  ttl   |  ładunek (24 B)         |   MIC (8 B)    |
 +--------+--------+--------+--------+----------------+--------+--------+------------------------+----------------+
 |<---------------------------- AAD (11 B) ----------------------->|
```

| Offset | Rozmiar | Pole | Opis |
|-------:|--------:|------|------|
| 0 | 1 | `ver` / `cls` | 4 starsze bity: wersja (1), 4 młodsze: klasa |
| 1 | 1 | `net_id` | identyfikator instalacji |
| 2 | 2 | `src` | nadawca |
| 4 | 2 | `dst` | odbiorca |
| 6 | 4 | `fcnt` | licznik ramek nadawcy w sesji (w JOIN: 0) |
| 10 | 1 | `sid` | identyfikator sesji (w JOIN: 0) |
| 11 | 1 | `ttl` | liczba przekazań, w wersji 1 zawsze 0; odrzucane `ttl > 2` |
| 12 | 24 | ładunek | rozdz. 5 i 6 |
| 36 | 8 | MIC | znacznik AES-CCM |

| `cls` | Nazwa | Kierunek | Klucz |
|------:|-------|----------|-------|
| 0 | `JOIN_REQ` | czujnik → bramka | `K_node` |
| 1 | `JOIN_ACK` | bramka → czujnik | `K_node` |
| 2 | `DATA` | obie strony | `K_s` |

**Kryptografia:** AES-128-CCM, nonce 13 B, MIC 8 B.
- AAD: bajty 0–10 nagłówka (wszystko poza `ttl`, które przekaźnik musi móc zmieniać). W JOIN do AAD dochodzi jawny nonce JOIN.
- Nonce dla `DATA`: `src ‖ dst ‖ fcnt ‖ cls ‖ sid ‖ 00 00 00`. Unikalny, bo `fcnt` nigdy się nie powtarza w sesji (ponowienie to nowa ramka z nowym `fcnt`).
- Nonce dla `JOIN_*`: `src ‖ dst ‖ nonce JOIN (8 B) ‖ cls`. Nonce JOIN jest losowy (TRNG).

## 5. Ustanowienie sesji (JOIN)

### 5.1 Klucze

| Klucz | Skąd | Gdzie | Okres życia |
|-------|------|-------|-------------|
| `K_node` (16 B) | `tools/provision_node.py` | Flash czujnika i `secrets/nodes.json` na bramce | do wymiany (`--rotate`), osobny dla każdego czujnika |
| `K_s` (16 B) | wyliczany przy JOIN | tylko RAM | jedna sesja, najwyżej 24 h |
| `K_hop` (16 B) | `tools/provision_node.py` | jak `K_node` | do ręcznej wymiany, **wspólny dla instalacji** |

`K_hop` wyznacza tylko kolejność kanałów. Jego wydobycie pozwala przewidywać kanały, ale nie czytać ani podrabiać ramek. `K_node` nigdy nie jest przesyłany radiem: do czujnika trafia przy programowaniu, do bramki przez SSH.

### 5.2 JOIN_REQ (czujnik → bramka)

| Offset ładunku | Rozmiar | Pole | Ochrona |
|---------------:|--------:|------|---------|
| 0 | 8 | `nonce_n`: losowy, nowy przy każdej próbie | jawny, w AAD |
| 8 | 12 | UID mikrokontrolera | szyfrowany |
| 20 | 2 | wersja firmware | szyfrowany |
| 22 | 2 | zero | szyfrowany |

### 5.3 JOIN_ACK (bramka → czujnik)

| Offset ładunku | Rozmiar | Pole | Ochrona |
|---------------:|--------:|------|---------|
| 0 | 8 | `nonce_g`: losowy | jawny, w AAD |
| 8 | 8 | echo `nonce_n` | szyfrowany |
| 16 | 2 | `T_poll` [s] | szyfrowany |
| 18 | 1 | flagi bramki | szyfrowany |
| 19 | 4 | `t_net`: czas sieci [ms] na końcu JOIN_ACK (0 bez skakania) | szyfrowany |
| 23 | 1 | zero | szyfrowany |

### 5.4 Klucz sesji

```
out = HMAC-SHA256(K_node, "RG1" ‖ adres_czujnika (2) ‖ nonce_n (8) ‖ nonce_g (8))
K_s = out[0..15],  sid = out[16]
```

### 5.5 Przebieg

**Czujnik:**
1. Losuje `nonce_n` i wysyła JOIN_REQ **na wszystkich kanałach po kolei**, kanał spotkań na końcu, kopie co 40 ms. Nie wie jeszcze, na którym kanale słucha bramka. Potem słucha na kanale spotkań.
2. Przyjmuje JOIN_ACK tylko z poprawnym MIC, od `0x0000`, do siebie i z echem swojego `nonce_n`. Tak uwierzytelnia bramkę.
3. Bez odpowiedzi ponawia z nowym `nonce_n`, w odstępach rosnących od 2 do 30 s (plus losowo 0–1 s).
4. Wylicza `K_s` i `sid`, zeruje liczniki, startuje zegar sesji. Stan uzbrojenia ustawia z flagi `ARMED`. Przy fladze `HOP` zaczyna skakać po kanałach.
5. Wysyła STATUS jako pierwszą ramkę sesji i ponawia go (do 3 razy), dopóki bramka nie odpowie.

**Bramka:**
1. Wybiera klucz po `src`; nieznany adres oznacza odrzucenie. Sprawdza MIC.
2. Jeśli UID nie zgadza się z przypiętym, odrzuca ramkę i zgłasza `uid_mismatch`.
3. Odrzuca `nonce_n`, który już widziała (pamięta 64 ostatnie). Wyjątek: ten sam `nonce_n` w ciągu 0,5 s to kolejna kopia z serii, pomijana bez alarmu. Przyjmuje najwyżej jeden JOIN_REQ czujnika na 2 s.
4. Losuje `nonce_g` i wysyła JOIN_ACK na kanale spotkań, po przewidywanym końcu serii.
5. **Dotychczasowa sesja działa, dopóki czujnik nie potwierdzi nowej pierwszą ramką DATA.** Powtórzony przez atakującego JOIN_REQ tworzy więc sesję, której nikt nie potwierdzi. Nie zrywa ona łącza i wygasa po 60 s.

## 6. Ramki DATA

### 6.1 Ładunek po odszyfrowaniu (24 B)

| Offset | Rozmiar | Pole |
|-------:|--------:|------|
| 0 | 1 | typ wiadomości |
| 1 | 1 | flagi nadawcy |
| 2 | 4 | `t_ms`: czas od początku sesji [ms] |
| 6 | 18 | treść, dopełniona zerami |

### 6.2 Flagi

| Bit | Czujnik | Bramka |
|----:|---------|--------|
| 0 | `ARMED`: uzbrojony | `ARMED`: żądany stan uzbrojenia |
| 1 | `LOCAL_ALARM`: lokalna logika wykryła ruch | – |
| 2 | `TAMPER`: obudowa otwarta | – |
| 3 | `JAMMED`: podejrzenie zagłuszania | – |
| 4 | `PENDING`: są niepotwierdzone zdarzenia | – |
| 5 | `RESPONSE`: odpowiedź na POLL | – |

Czujnik ustawia uzbrojenie według flagi `ARMED` z każdej ramki bramki, więc zgubiona komenda nie rozjedzie stanu. Po starcie, do pierwszego JOIN_ACK, czujnik jest uzbrojony.

### 6.3 Wiadomości

**EVENT (0x01, czujnik → bramka): impulsy z linki**

| Offset | Rozmiar | Pole |
|-------:|--------:|------|
| 0 | 2 | `event_id`: numer zdarzenia (wspólny dla EVENT i TAMPER, startuje od losowej wartości, pomija 0) |
| 2 | 1 | liczba impulsów, 1–6 |
| 3 | 4 | czas pierwszego impulsu w zegarze sesji (int32, może być ujemny dla impulsu sprzed sesji) |
| 7 | 2 × (n − 1) | odstępy między impulsami [ms] |

**TAMPER (0x02, czujnik → bramka)**

| Offset | Rozmiar | Pole |
|-------:|--------:|------|
| 0 | 2 | `event_id` |
| 2 | 1 | 1 = otwarta, 0 = zamknięta |
| 3 | 4 | czas zmiany (int32) |

**STATUS (0x03, czujnik → bramka): odpowiedź na POLL**

| Offset | Rozmiar | Pole |
|-------:|--------:|------|
| 0 | 4 | `fcnt` odpytania, na które odpowiada (0 w pierwszej ramce sesji) |
| 4 | 4 | wszystkie impulsy od startu |
| 8 | 2 | ostatni `event_id` |
| 10 | 1 | niepotwierdzone zdarzenia |
| 11 | 1 | RSSI odebranego POLL [dBm] |
| 12 | 1 | tło RF [dBm] |
| 13 | 4 | czas pracy [s] |

**ACK (0x10, obie strony):** `fcnt` potwierdzanej ramki (4 B) i `event_id` (2 B, 0 jeśli nie dotyczy). Zdarzenie potwierdza się po `event_id`, bo każde ponowienie ma nowy `fcnt`.

**POLL (0x11, bramka → czujnik):** bez treści. Wyzwaniem jest `fcnt` tej ramki.

**CMD (0x12, bramka → czujnik):** komenda (1 B) i argument (1 B): `ARM` (1), `DISARM` (2), `IDENTIFY` (3, argument = sekundy migania), `REKEY` (4). Czujnik potwierdza ją ramką ACK; REKEY wykonuje po wysłaniu ACK.

## 7. Odbiór ramki DATA

Sprawdzenia w tej kolejności. **Stan sesji zmienia się dopiero po przyjęciu ramki.**

1. Długość 44, nasz `net_id`, wersja 1, znana klasa, `ttl ≤ 2`.
2. `src` i `dst` pasują do sesji.
3. `sid` równy bieżącej sesji (u bramki także oczekującej).
4. `fcnt` większy od ostatnio przyjętego.
5. Poprawny MIC, potem odszyfrowanie.
6. Znany typ, poprawne pola, zerowe dopełnienie.
7. Czas: `skew = t_ms − czas_lokalny_sesji`, przyjęcie gdy `|skew − offset| ≤ 2 s`. Potem `offset ← offset + (skew − offset) / 8` (śledzenie dryfu zegara).

Punkt 7 chroni przed RollJam: nagrana i odtworzona później ramka ma świeży `fcnt`, ale spóźniony czas. Bramka liczy odrzucenia według przyczyny, a seria błędów MIC lub powtórzeń od jednego adresu daje alarm `auth_failures`.

## 8. Procedury

### 8.1 Odpytywanie i nadzór

- Bramka wysyła POLL do każdego czujnika co `T_poll` (5 s).
- Czujnik odpowiada STATUS albo najstarszym niepotwierdzonym zdarzeniem (bramka potwierdza je ACK).
- 3 kolejne braki odpowiedzi dają alarm `supervision_lost`, pierwsza odpowiedź po nim `supervision_restored`.
- Gdy istnieje sesja oczekująca, a bieżąca nie odpowiada, co drugie odpytanie idzie w sesji oczekującej.
- Czujnik, który przez 3 × `T_poll` nie odebrał POLL, uznaje sesję za utraconą i robi JOIN od nowa.

```mermaid
sequenceDiagram
    participant N as Czujnik
    participant G as Bramka
    participant C as Centrala
    loop co T_poll
        G->>N: POLL
        alt brak zaległych zdarzeń
            N->>G: STATUS
        else zaległe zdarzenie
            N->>G: EVENT (najstarsze niepotwierdzone)
            G->>N: ACK
        end
    end
    Note over G: 3 braki odpowiedzi
    G->>C: alarm supervision_lost
```

### 8.2 Zdarzenia

1. Czujnik zbiera impulsy z B1. Po 300 ms ciszy albo po 6 impulsach tworzy zdarzenie.
2. Wysyła EVENT od razu i czeka 250 ms na ACK. Bramka odpowiada najwcześniej po `RG_REPLY_DELAY_MS` = 30 ms, bo czujnik po nadaniu potrzebuje chwili, zanim znów odbiera.
3. Bez ACK ponawia do 3 razy po losowym odstępie 100–500 ms.
4. Potem zdarzenie czeka w buforze i idzie w odpowiedzi na najbliższe POLL. **Zagłuszanie samych zdarzeń nic nie da, a zagłuszanie odpowiedzi uruchomi alarm nadzoru.**
5. Bramka przekazuje każde zdarzenie do centrali raz (pamięta 64 ostatnie `event_id`).
6. Lokalna logika działa bez radia: 3 impulsy w 2 s przy uzbrojeniu dają `LOCAL_ALARM`.

TAMPER (B2) przechodzi tę samą drogę.

```mermaid
sequenceDiagram
    participant N as Czujnik
    participant G as Bramka
    participant C as Centrala
    N->>G: EVENT id=7 (3 impulsy)
    G->>N: ACK id=7
    G->>C: MQTT: event
    Note over N,G: przy zagłuszaniu
    N-xG: EVENT id=8 i 3 ponowienia (zagłuszone)
    G->>N: POLL
    N->>G: EVENT id=8 (RESPONSE, PENDING)
    G->>N: ACK id=8
```

### 8.3 Komendy

Bramka odrzuca komendę starszą niż 30 s albo z powtórzonym `cmd_id`, wysyła CMD, czeka na ACK (z ponowieniami) i publikuje wynik. ARM/DISARM zmieniają też flagę `ARMED` w kolejnych ramkach.

### 8.4 Wykrywanie zagłuszania

- **Bramka:** gdy nie odbiera ramki, co 100 ms mierzy RSSI. Tło to 10. percentyl próbek z ok. 10 minut. Zajętość liczy osobno dla każdego kanału. Poziom o 20 dB ponad tło przez ponad 1 s bez poprawnej ramki daje alarm `jamming` z listą kanałów, a powrót do tła daje `jamming_cleared`. W czasie alarmu tło się nie uczy: trwały wzrost tła daje alarm do ręcznej oceny.
- **Czujnik:** co 50 ms mierzy RSSI. Poziom o 20 dB ponad tło przez ponad 1 s ustawia flagę `JAMMED` na 60 s. Bramka dowie się o niej z kolejnych ramek, także gdy zagłuszanie było tylko przy czujniku.
- **Wzmocnienie odbiornika:** SX1276 po silnej ramce zostaje ok. 48 dB mniej czuły, dopóki nie zapisze się `RegLna`. Jedna silna ramka mogłaby więc „ogłuszyć” odbiornik. Obie strony po każdej ramce restartują odbiornik z pełnym wzmocnieniem.
- **Strażnicy w bramce:** restart odbiornika, gdy po preambule słowo synchronizacji nie przychodzi przez 4 ms (silny sygnał z kanału sąsiedniego potrafi zablokować odbiornik) albo gdy ramka nie kończy się w 20 ms.

### 8.5 Skakanie po kanałach

Cel: zagłuszacz jednego kanału nie przerywa łącza, a bramka go wykrywa. Skakanie włącza bramka (`RG_HOPPING=1`, domyślnie), czujnik dostosowuje się do flagi `HOP` w JOIN_ACK.

**Kanał.** Kanał `k` = 0–4 to `868,3 MHz + (k − 2) × 100 kHz`. Czas sieci `t_net` [ms] liczy bramka. Slot `n = t_net / 1000`. W slocie `n` cała sieć pracuje na kanale:

```
kanał(n) = uint32_be( AES-128_{K_hop}( "RGHOP" ‖ n (4 B) ‖ 00 × 7 )[0..3] ) mod 5
```

**Synchronizacja.** Czujnik dostaje `t_net` w JOIN_ACK, a potem koryguje zegar przy każdej ramce bramki, najwyżej o 250 ms na ramkę (ramka opóźniona przez atakującego nie przestawi go bardziej). Zegar czujnika (oscylator RC, bez kwarcu) spieszy się o ok. 0,9 %, więc czujnik szacuje też tempo zegara (do ±2 %). Dzięki temu nawet 6 zgubionych odpytań z rzędu nie wyprowadza go z synchronizacji.

**Okna nadawania.** Nikt nie nadaje bliżej niż 100 ms od granicy slotu. Bramka nadaje w 100–800 ms slotu (zostawia czas na odpowiedź), czujnik w 100–900 ms. Zdarzenia czekają na okno.

**Czego skakanie nie daje:**
- odbiornik SDR obejmujący całe podpasmo (≥ 0,6 MHz) widzi każdą ramkę: poufność daje AES-CCM, nie skakanie;
- zagłuszacz szerokopasmowy albo śledzący nadal przerywa łącze: wtedy działa nadzór;
- czas sieci jest 32-bitowy: co 49,7 dnia jeden slot jest krótszy, co może kosztować jedną ramkę.

### 8.6 Nowa sesja

Czujnik robi JOIN po starcie, po utracie sesji, po komendzie REKEY i gdy sesja ma 24 h. Bramka po restarcie nie ma sesji, a czujnik zauważy brak odpytań i zrobi JOIN w ciągu 3 × `T_poll`.

## 9. Alarmy bramki

| Alarm | Kiedy |
|-------|-------|
| `supervision_lost` / `supervision_restored` | 8.1 |
| `jamming` / `jamming_cleared` | 8.4 |
| `auth_failures` | ≥ 5 ramek z błędnym MIC, powtórzonych lub spóźnionych od jednego adresu w minutę |
| `uid_mismatch` | JOIN z poprawnym kluczem, ale innym UID |

Alarmy ruchu i sabotażu obudowy podnosi centrala na podstawie zdarzeń.

## 10. Bramka–centrala (MQTT)

MQTT 3.1.1 po TLS 1.3, port 8883, certyfikaty obu stron z CA projektu. Nazwą użytkownika jest CN certyfikatu, a ACL brokera ogranicza bramkę do jej tematów. Wiadomości to JSON z polem `"v": 1`, QoS 1, czas w ISO 8601 UTC, adres czujnika jako 4 cyfry hex (`"0001"`).

| Temat | Kierunek | Zawartość |
|-------|----------|-----------|
| `rg/v1/gw/{gw}/status` | bramka → centrala, retained | stan bramki: `state`, tło RF, `jamming`, `jammed_channels_mhz`, `hopping`, liczniki radia, lista czujników. Last Will: `{"v":1,"state":"offline"}` |
| `rg/v1/gw/{gw}/node/{node}/event` | bramka → centrala | `kind: "pulses"` (czasy impulsów) albo `kind: "tamper"` (`opened`), `event_id`, RSSI, flagi |
| `rg/v1/gw/{gw}/node/{node}/status` | bramka → centrala | `link` (`ok`, `lost`, `joining`), RSSI w obie strony, tło, liczniki, wiek sesji, flagi |
| `rg/v1/gw/{gw}/alarm` | bramka → centrala | `kind`, `node`, `detail` |
| `rg/v1/gw/{gw}/cmd` | centrala → bramka | `cmd_id`, `node`, `action` (`arm`, `disarm`, `identify`, `rekey`), `arg`, `issued_at` |
| `rg/v1/gw/{gw}/cmd/result` | bramka → centrala | `cmd_id`, `status` (`done`, `rejected`, `failed`), `detail` |

## 11. Czas nadawania

| Wielkość | Wartość |
|----------|---------|
| Jedna ramka | (5 + 3 + 1 + 44 + 2) B × 8 / 50 kb/s ≈ **8,8 ms** |
| Bramka, jeden czujnik, `T_poll` = 5 s | ok. 0,18 % czasu |
| Pojemność przy `T_poll` = 60 s | ok. 50 czujników na bramkę |
| JOIN (5 kopii) | 44 ms na próbę |

Limit 1 % dotyczy całego podpasma, nie kanału. Obie strony liczą czas nadawania łącznie dla wszystkich kanałów (10 ms na sekundę, zapas 2 s).
