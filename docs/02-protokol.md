# Roller Guard: specyfikacja protokołu (wersja 1)

> Dokument normatywny dla obu implementacji: firmware czujnika (C, `node/firmware`) i bramki (Python, `gateway/proto`).
> Uzasadnienie decyzji: [01-architektura.md](01-architektura.md).
> Stałe: [common/rg_protocol.h](../common/rg_protocol.h), parametry radia: [common/radio_params.h](../common/radio_params.h).
> Zgodność implementacji pilnują wektory testowe [common/rg_test_vectors.h](../common/rg_test_vectors.h).

## 1. Konwencje

- Liczby wielobajtowe są **big-endian** (sieciowa kolejność bajtów).
- `‖` oznacza konkatenację. `x[a..b]` to bajty od `a` do `b` włącznie.
- Nazwy stałych w postaci `RG_*` pochodzą z `common/rg_protocol.h`. Ich wartości podano w nawiasach.
- Pola zarezerwowane i dopełnienie mają wartość zero. **Odbiorca odrzuca wiadomość z niezerowym dopełnieniem.** Dzięki temu rozjazd implementacji wychodzi od razu.

## 2. Warstwa fizyczna

| Parametr | Wartość |
|----------|---------|
| Częstotliwość | 5 kanałów 868,1 / 868,2 / **868,3** / 868,4 / 868,5 MHz, co 100 kHz (podpasmo 868,0–868,6 MHz: 25 mW ERP, cykl pracy ≤ 1 %). 868,3 MHz to kanał spotkań. Wybór kanału: rozdz. 8.5 |
| Modulacja | FSK, 50 kb/s, dewiacja 25 kHz, pasmo odbiornika 50 kHz |
| Moc | 14 dBm |
| Preambuła | 5 B |
| Słowo synchronizacji | 3 B |
| Pakiet | zmienna długość (bajt długości), CRC-16 sprzętowe, wybielanie danych |

Ramka protokołu ma zawsze `RG_FRAME_LEN` (44) bajty. Pakiet o innej długości jest odrzucany.

Parametry modulacji są stałe i jawne (zasada Kerckhoffsa). Rozważaliśmy dynamiczną zmianę modulacji albo przepływności, ale odrzuciliśmy ją: nie dodaje tajemnicy, której atakujący z SDR nie odczyta w kilka sekund, a komplikuje synchronizację i testy. Odporność na zagłuszanie daje skakanie po kanałach (rozdz. 8.5), a poufność i autentyczność kryptografia (rozdz. 4).

CRC-16 warstwy fizycznej służy tylko do odsiewania przekłamań. **Nie jest zabezpieczeniem**, bo każdy może je przeliczyć. Integralność zapewnia MIC (rozdz. 4).

## 3. Adresacja

| Adres | Znaczenie |
|-------|-----------|
| `0x0000` | bramka (`RG_ADDR_GATEWAY`) |
| `0x0001`–`0xFFFE` | czujniki, nadawane przy provisioningu (`tools/provision_node.py`) |
| `0xFFFF` | zarezerwowany (`RG_ADDR_BROADCAST`), w wersji 1 nieużywany |

`net_id` (`RG_NET_ID` = `0x5A`) odróżnia naszą instalację od innych systemów na tej samej częstotliwości. Ramki z obcym `net_id` są liczone jako obce i odrzucane bez dalszej analizy.

## 4. Ramka

### 4.1 Układ

```
 0        1        2        4        6               10       11       12                       36               44
 +--------+--------+--------+--------+----------------+--------+--------+------------------------+----------------+
 |ver|cls | net_id |  src   |  dst   |      fcnt      |  sid   |  ttl   |  ładunek (24 B)         |   MIC (8 B)    |
 +--------+--------+--------+--------+----------------+--------+--------+------------------------+----------------+
 |<---------------------------- AAD (11 B) ----------------------->|
```

| Offset | Rozmiar | Pole | Opis |
|-------:|--------:|------|------|
| 0 | 1 | `ver` / `cls` | starsze 4 bity: wersja (`RG_VERSION` = 1), młodsze 4 bity: klasa ramki |
| 1 | 1 | `net_id` | identyfikator instalacji |
| 2 | 2 | `src` | adres nadawcy |
| 4 | 2 | `dst` | adres odbiorcy |
| 6 | 4 | `fcnt` | licznik ramek nadawcy w bieżącej sesji (w JOIN: 0) |
| 10 | 1 | `sid` | identyfikator sesji (w JOIN: 0) |
| 11 | 1 | `ttl` | pozostała liczba przekazań. W wersji 1 zawsze 0, odbiorca odrzuca `ttl > RG_TTL_MAX` (2) |
| 12 | 24 | ładunek | zależny od klasy (rozdz. 5 i 6) |
| 36 | 8 | MIC | znacznik AES-CCM |

### 4.2 Klasy ramek

| `cls` | Nazwa | Kierunek | Klucz |
|------:|-------|----------|-------|
| 0 | `JOIN_REQ` | węzeł → bramka | `K_node` |
| 1 | `JOIN_ACK` | bramka → węzeł | `K_node` |
| 2 | `DATA` | w obie strony | `K_s` |

### 4.3 Ochrona kryptograficzna

- **Algorytm:** AES-128-CCM, nonce 13 B, MIC 8 B (`RG_MIC_LEN`).
- **AAD:** bajty 0..10 nagłówka, czyli wszystko poza `ttl`. W ramkach JOIN do AAD dochodzi jawny nonce JOIN (rozdz. 5).
- **`ttl` nie jest chronione**, bo przekaźnik musi móc je zmniejszać. Skutki manipulacji ogranicza górna granica `RG_TTL_MAX`.
- **Nonce CCM dla `DATA`:** `src (2) ‖ dst (2) ‖ fcnt (4) ‖ cls (1) ‖ sid (1) ‖ 00 00 00`.
- **Nonce CCM dla `JOIN_*`:** `src (2) ‖ dst (2) ‖ nonce JOIN (8) ‖ cls (1)`.
- **Unikalność nonce:**
  - w `DATA` zapewnia ją `fcnt`, którego nadawca nigdy nie powtarza w sesji (ponowienie wysyłki to nowa ramka z nowym `fcnt`),
  - w `JOIN_*` zapewnia ją losowy 64-bitowy nonce z generatora sprzętowego (TRNG) albo z `os.urandom`.

## 5. Ustanowienie sesji (JOIN)

### 5.1 Klucze

| Klucz | Długość | Gdzie powstaje | Gdzie jest przechowywany | Okres życia |
|-------|---------|----------------|--------------------------|-------------|
| `K_node` | 16 B | `tools/provision_node.py`, z CSPRNG systemu | Flash czujnika (wkompilowany z `secrets/nodes/node_XXXX.h`) i rejestr bramki `secrets/nodes.json` (prawa 0600) | do rotacji (`--rotate`), osobny dla każdego czujnika |
| `K_s` | 16 B | po obu stronach z KDF przy JOIN | tylko RAM | jedna sesja, najwyżej `RG_SESSION_MAX_AGE_S` (24 h) |
| `K_hop` | 16 B | `tools/provision_node.py` przy pierwszym uruchomieniu, z CSPRNG | jak `K_node`: flash czujników i pole `hop_key` w `secrets/nodes.json` | do ręcznej wymiany; **wspólny dla instalacji** |

`K_hop` wyznacza tylko kolejność kanałów (rozdz. 8.5). Nie chroni poufności ani autentyczności ramek. Jego wydobycie z jednego czujnika pozwala przewidywać kanały, czyli ułatwia zagłuszanie wąskopasmowe, ale nie pozwala czytać ani podrabiać ramek.

Dystrybucja `K_node` odbywa się poza radiem. Klucz trafia do czujnika przy programowaniu (SWD), a do bramki jako plik kopiowany przez SSH. W eterze `K_node` nigdy się nie pojawia, ani jawnie, ani zaszyfrowany.

### 5.2 JOIN_REQ (węzeł → bramka)

Nagłówek: `cls = 0`, `src` = adres węzła, `dst = 0x0000`, `fcnt = 0`, `sid = 0`, `ttl = 0`.

| Offset ładunku | Rozmiar | Pole | Ochrona |
|---------------:|--------:|------|---------|
| 0 | 8 | `nonce_n`: losowy, z TRNG, nowy przy każdej próbie | jawny, w AAD |
| 8 | 12 | UID mikrokontrolera | szyfrowany |
| 20 | 2 | wersja firmware (`major << 8 \| minor`) | szyfrowany |
| 22 | 2 | zero | szyfrowany |

Szyfrogram ma 16 B, MIC 8 B. AAD = nagłówek[0..10] ‖ `nonce_n`.

### 5.3 JOIN_ACK (bramka → węzeł)

Nagłówek: `cls = 1`, `src = 0x0000`, `dst` = adres węzła, `fcnt = 0`, `sid = 0`, `ttl = 0`.

| Offset ładunku | Rozmiar | Pole | Ochrona |
|---------------:|--------:|------|---------|
| 0 | 8 | `nonce_g`: losowy | jawny, w AAD |
| 8 | 8 | echo `nonce_n` | szyfrowany |
| 16 | 2 | `T_poll` [s]: odstęp odpytywania | szyfrowany |
| 18 | 1 | flagi bramki (`RG_GF_*`) | szyfrowany |
| 19 | 4 | `t_net`: czas sieci [ms] na końcu nadawania JOIN_ACK (rozdz. 8.5); 0, gdy bramka nie skacze | szyfrowany |
| 23 | 1 | zero | szyfrowany |

### 5.4 Klucz sesyjny

```
out = HMAC-SHA256(K_node, "RG1" ‖ adres_węzła (2) ‖ nonce_n (8) ‖ nonce_g (8))
K_s = out[0..15]
sid = out[16]
```

### 5.5 Reguły

**Węzeł:**
1. Losuje `nonce_n` z TRNG i wysyła JOIN_REQ **serią na wszystkich kanałach**: 868,1, 868,2, 868,4, 868,5 i na końcu 868,3 MHz (kanał spotkań). Kopie startują co `RG_HOP_BURST_STEP_MS` (40 ms). Węzeł przed JOIN nie zna kanału, na którym bramka akurat słucha (rozdz. 8.5), a seria trafia na każdy. Po serii węzeł słucha na kanale spotkań.
2. Czeka na JOIN_ACK do następnej próby. Przyjmuje go tylko, jeśli MIC jest poprawny, `src = 0x0000`, `dst` to jego adres, a echo równa się wysłanemu `nonce_n`. W ten sposób uwierzytelnia bramkę: tylko posiadacz `K_node` zbuduje poprawny JOIN_ACK z jego `nonce_n`.
3. Bez odpowiedzi ponawia z **nowym** `nonce_n` po odstępie rosnącym wykładniczo od 2 s (nie krócej niż `RG_JOIN_MIN_INTERVAL_MS` bramki) do 30 s, z losowym dodatkiem 0–1 s. Spóźniony JOIN_ACK na poprzednie żądanie nie przejdzie sprawdzenia echa.
4. Po przyjęciu liczy `K_s` i `sid`, zeruje liczniki i startuje zegar sesji (`t = 0` w chwili odbioru JOIN_ACK).
5. Ustawia stan uzbrojenia według flagi `RG_GF_ARMED`. Przy fladze `RG_GF_HOP` startuje zegar sieci od `t_net` i od tej chwili skacze po kanałach (rozdz. 8.5).
6. Wysyła STATUS jako pierwszą ramkę sesji. Ta ramka potwierdza bramce nową sesję. Dopóki nie przyjmie żadnej ramki bramki w nowej sesji, ponawia STATUS do 3 razy co 1,5–2 s. Ponowienia wyzwala tylko brak uwierzytelnionej odpowiedzi, więc atakujący nie może nimi sterować.

**Bramka:**
1. Klucz wybiera po polu `src`. Nieznany adres oznacza odrzucenie.
2. Sprawdza MIC.
3. Jeśli w rejestrze jest przypięty UID, a się nie zgadza, odrzuca ramkę i zgłasza alarm `uid_mismatch`. Bez przypiętego UID przyjmuje ramkę, ale ostrzega.
4. Odrzuca JOIN_REQ z `nonce_n`, który już widziała (pamięta ostatnie 64 na węzeł): to powtórzenie nagranej ramki. Wyjątek: ten sam `nonce_n` w ciągu 0,5 s od pierwszego odbioru to kolejna kopia z serii (pkt 1 węzła). Taka kopia jest pomijana bez alarmu. Przyjmuje najwyżej jeden JOIN_REQ danego węzła na `RG_JOIN_MIN_INTERVAL_MS`.
5. Losuje `nonce_g`, wysyła JOIN_ACK i tworzy **sesję oczekującą**. JOIN_ACK idzie zawsze na kanale spotkań, po przewidywanym końcu serii: `(kopie pozostałe po usłyszanej) × RG_HOP_BURST_STEP_MS + RG_HOP_JOIN_DELAY_MS` od odbioru. Zegar sesji startuje po zakończeniu nadawania JOIN_ACK. Przy skakaniu w tej samej chwili `t_net` z ramki.
6. **Dotychczasowa sesja pozostaje ważna, dopóki pierwsza ramka DATA nie zostanie poprawnie przyjęta w sesji oczekującej.** Dopiero wtedy sesja oczekująca zastępuje dotychczasową. Powtórzony przez atakującego JOIN_REQ (np. po restarcie bramki, która nie pamięta starych `nonce_n`) tworzy więc tylko sesję, której nikt nie potwierdzi. Nie zrywa ona działającego łącza i wygasa po 60 s.

## 6. Ramki DATA

### 6.1 Ładunek po odszyfrowaniu (24 B)

| Offset | Rozmiar | Pole |
|-------:|--------:|------|
| 0 | 1 | typ wiadomości (`RG_MSG_*`) |
| 1 | 1 | flagi nadawcy: `RG_NF_*` od węzła, `RG_GF_*` od bramki |
| 2 | 4 | `t_ms`: czas nadawcy od początku sesji [ms] |
| 6 | 18 | treść zależna od typu, dopełniona zerami |

**Typ jest zaszyfrowany, a wszystkie ramki mają tę samą długość.** Podsłuchujący nie odróżni alarmu od odpowiedzi na odpytanie.

### 6.2 Flagi

| Bit | Węzeł (`RG_NF_*`) | Bramka (`RG_GF_*`) |
|----:|-------------------|--------------------|
| 0 | `ARMED`: lokalna logika uzbrojona | `ARMED`: żądany stan uzbrojenia węzła |
| 1 | `LOCAL_ALARM`: lokalna logika wykryła ruch, zatrzaśnięte do rozbrojenia | – |
| 2 | `TAMPER`: obudowa otwarta | – |
| 3 | `JAMMED`: węzeł podejrzewa zagłuszanie | – |
| 4 | `PENDING`: są niepotwierdzone zdarzenia | – |
| 5 | `RESPONSE`: ramka odpowiada na POLL | – |

Węzeł po każdej ramce bramki ustawia stan uzbrojenia według `RG_GF_ARMED`. Stan jest więc synchronizowany przy każdym odpytaniu, nawet jeśli komenda ARM/DISARM zaginęła. Po starcie, do pierwszego JOIN_ACK, węzeł jest uzbrojony (zasada bezpiecznego stanu domyślnego): lokalna logika alarmowa działa także wtedy, gdy bramka jest niedostępna od początku. Bramka też domyślnie żąda uzbrojenia (`RG_ARMED_DEFAULT`), dopóki centrala nie rozbroi węzła.

### 6.3 Treść wiadomości

**`EVENT` (0x01, węzeł → bramka): seria impulsów z linki**

| Offset treści | Rozmiar | Pole |
|--------------:|--------:|------|
| 0 | 2 | `event_id`: numer zdarzenia węzła, wspólny dla EVENT i TAMPER. Po starcie węzła zaczyna się od losowej wartości (TRNG) i rośnie o 1, z pominięciem 0. Dzięki temu po restarcie nie powtarza numerów, które bramka już widziała |
| 2 | 1 | `count`: liczba impulsów, 1..`RG_EVENT_MAX_PULSES` (6) |
| 3 | 4 | `t_first_ms`: czas pierwszego impulsu w zegarze sesji, int32. Może być ujemny dla impulsu zarejestrowanego przed bieżącą sesją, np. podczas zagłuszania |
| 7 | 2 × (`count` − 1) | odstępy między kolejnymi impulsami [ms], uint16 |

Dłuższa seria to kilka kolejnych zdarzeń. Centrala składa je po znacznikach czasu.

**`TAMPER` (0x02, węzeł → bramka): zmiana stanu styku obudowy**

| Offset treści | Rozmiar | Pole |
|--------------:|--------:|------|
| 0 | 2 | `event_id` |
| 2 | 1 | 1 = obudowa otwarta, 0 = zamknięta |
| 3 | 4 | `t_change_ms`: czas zmiany w zegarze sesji, int32, może być ujemny |

**`STATUS` (0x03, węzeł → bramka): odpowiedź na POLL**

| Offset treści | Rozmiar | Pole |
|--------------:|--------:|------|
| 0 | 4 | `poll_fcnt`: `fcnt` odpytania, na które to odpowiedź (0 w pierwszej ramce sesji) |
| 4 | 4 | `pulse_total`: wszystkie impulsy od startu węzła |
| 8 | 2 | `last_event_id`: ostatnie wygenerowane zdarzenie |
| 10 | 1 | `pending`: niepotwierdzone zdarzenia w buforze |
| 11 | 1 | `rssi_poll`: RSSI odebranego POLL [dBm], int8 |
| 12 | 1 | `noise_floor`: tło RF zmierzone przez węzeł [dBm], int8 |
| 13 | 4 | `uptime_s` |

**`ACK` (0x10, w obie strony)**

| Offset treści | Rozmiar | Pole |
|--------------:|--------:|------|
| 0 | 4 | `acked_fcnt`: `fcnt` potwierdzanej ramki |
| 4 | 2 | `event_id` potwierdzanego zdarzenia, 0 jeśli nie dotyczy |

Zdarzenie jest potwierdzone po `event_id`, a nie po `fcnt`, bo każde ponowienie ma nowy `fcnt`.

**`POLL` (0x11, bramka → węzeł):** treść pusta. Wyzwaniem jest `fcnt` tej ramki, a żądany stan uzbrojenia jest we flagach.

**`CMD` (0x12, bramka → węzeł)**

| Offset treści | Rozmiar | Pole |
|--------------:|--------:|------|
| 0 | 1 | komenda: `ARM` (1), `DISARM` (2), `IDENTIFY` (3, argument = sekundy migania), `REKEY` (4) |
| 1 | 1 | argument |

Węzeł potwierdza CMD ramką ACK (`acked_fcnt` = `fcnt` komendy). REKEY wykonuje po wysłaniu ACK.

## 7. Odbiór ramki DATA

Kolejność sprawdzeń jest obowiązkowa: najpierw tanie, bez klucza, potem kryptografia, na końcu czas. **Stan sesji zmienia się dopiero po przyjęciu ramki**, więc ramka odrzucona na dowolnym etapie niczego nie przestawia.

1. Długość = 44, `net_id` nasz, `ver = 1`, znana klasa, `ttl ≤ RG_TTL_MAX`. Inaczej odrzucenie bez kryptografii.
2. `src` i `dst` pasują do sesji.
3. `sid` równy sesji (u bramki: bieżącej albo oczekującej).
4. `fcnt` > ostatnio przyjęty z tej sesji (ochrona przed powtórzeniem).
5. MIC poprawny, potem odszyfrowanie.
6. Znany typ wiadomości, poprawne pola, zerowe dopełnienie.
7. **Znacznik czasu:** `skew = t_ms − czas_lokalny_sesji`. Ramka jest przyjęta, jeśli `|skew − offset| ≤ RG_TIME_WINDOW_MS` (2 s). Po przyjęciu `offset ← offset + (skew − offset) / 8`, co pozwala śledzić dryf zegara kwarcowego.
8. Zapamiętanie `fcnt` i aktualizacja `offset`.

Punkt 7 chroni przed atakiem „zagłusz, nagraj, odtwórz później” (*RollJam*). Ramka, której odbiorca nigdy nie widział, ma świeży `fcnt` i przeszłaby punkt 4, ale jej znacznik czasu jest spóźniony.

Bramka zlicza odrzucenia według przyczyny: obca sieć, format, sesja, powtórzenie, MIC, czas. Seria błędów MIC lub powtórzeń z adresu znanego węzła daje alarm `auth_failures` (rozdz. 9).

## 8. Procedury

### 8.1 Odpytywanie i nadzór

- Bramka wysyła POLL do każdego węzła co `T_poll` (`RG_POLL_INTERVAL_S`, w demo 5 s).
- Węzeł odpowiada w ciągu `RG_ACK_TIMEOUT_MS`:
  - **STATUS** z flagą `RESPONSE`, jeśli nie ma zaległych zdarzeń,
  - **najstarszym niepotwierdzonym EVENT/TAMPER** z flagą `RESPONSE`, jeśli ma zaległe. Bramka potwierdza je ACK.
- `RG_SUPERVISION_MISSES` (3) kolejnych braków poprawnej odpowiedzi oznacza alarm `supervision_lost`. Pierwsza poprawna odpowiedź po alarmie daje `supervision_restored`.
- Bramka odpytuje w sesji bieżącej. Jeśli istnieje sesja oczekująca, a bieżąca nie odpowiedziała na ostatnie odpytanie, co drugie odpytanie idzie w sesji oczekującej. Węzeł po restarcie i JOIN potwierdza więc nową sesję najpóźniej po kilku sekundach, a sesja z powtórzonego JOIN_REQ nie odbiera odpytań działającemu łączu.
- Każda poprawnie przyjęta ramka węzła (nie tylko STATUS) liczy się jako odpowiedź.
- Węzeł, który przez `RG_SUPERVISION_MISSES × T_poll` nie odebrał poprawnego POLL, uznaje sesję za utraconą: ustawia `JAMMED`, jeśli tło RF jest wysokie, i wykonuje JOIN ponownie.

```mermaid
sequenceDiagram
    participant N as Czujnik
    participant G as Bramka
    participant C as Centrala
    loop co T_poll
        G->>N: DATA{POLL} flagi: ARMED
        alt brak zaległych zdarzeń
            N->>G: DATA{STATUS: poll_fcnt, liczniki, RSSI} flagi: RESPONSE
        else zaległe zdarzenie
            N->>G: DATA{EVENT, najstarsze niepotwierdzone} flagi: RESPONSE | PENDING
            G->>N: DATA{ACK event_id}
        end
    end
    Note over G: 3 kolejne braki odpowiedzi
    G->>C: alarm supervision_lost
```

### 8.2 Zdarzenia

1. Węzeł zbiera impulsy (przycisk B1, odpytywany co 5 ms z eliminacją drgań styków 20 ms; przerwania EXTI są zajęte przez linie DIO radia). Po `RG_PULSE_GATHER_MS` (300 ms) ciszy albo po `RG_EVENT_MAX_PULSES` impulsach tworzy zdarzenie z kolejnym `event_id` i wstawia je do bufora.
2. Wysyła EVENT od razu i czeka `RG_ACK_TIMEOUT_MS` (250 ms) na ACK z tym `event_id`. Bramka wysyła ACK najwcześniej `RG_REPLY_DELAY_MS` (30 ms) po odebraniu ramki, bo węzeł po własnym nadaniu potrzebuje chwili, zanim znów odbiera. Przy skakaniu ACK idzie dodatkowo w oknie nadawania slotu (8.5), więc w najgorszym razie ok. 230 ms po ramce.
3. Bez ACK ponawia do `RG_MAX_RETRIES` razy po losowym odstępie (TRNG, 100–500 ms). Każde ponowienie to nowa ramka z nowym `fcnt`.
4. Po wyczerpaniu prób zdarzenie zostaje w buforze (flaga `PENDING`) i jest dostarczane w odpowiedziach na POLL (8.1). **Atakujący, który zagłusza tylko spontaniczne ramki, i tak przepuści zdarzenie w odpowiedzi na odpytanie. Jeśli zagłuszy także odpowiedzi, uruchomi alarm nadzoru.**
5. Bramka przekazuje do centrali każde zdarzenie raz, nawet jeśli dotarło kilka razy. Deduplikuje po `event_id` (ostatnie 64 numery danego węzła).
6. **Lokalna logika** działa niezależnie od radia. Jeśli węzeł jest uzbrojony, a w oknie `RG_PULSE_WINDOW_MS` (2 s) wystąpi `RG_PULSE_ALARM_COUNT` (3) impulsów, ustawia `LOCAL_ALARM` i sygnalizuje alarm diodą.

TAMPER (przycisk B2) przechodzi tę samą ścieżkę co EVENT.

```mermaid
sequenceDiagram
    participant N as Czujnik
    participant G as Bramka
    participant C as Centrala
    N->>N: B1: impulsy, 300 ms ciszy
    N->>G: DATA{EVENT id=7: 3 impulsy}
    G->>N: DATA{ACK event_id=7}
    G->>C: MQTT: event (3 impulsy, czasy bezwzględne)
    C->>C: analiza: ruch rolety → alarm
    Note over N,G: wariant z zagłuszaniem
    N-xG: DATA{EVENT id=8} (zagłuszona)
    N-xG: 3 ponowienia, losowe odstępy (zagłuszone)
    N->>N: id=8 w buforze, flaga PENDING
    G->>N: DATA{POLL}
    N->>G: DATA{EVENT id=8} flagi: RESPONSE | PENDING
    G->>N: DATA{ACK event_id=8}
```

### 8.3 Komendy

Centrala wysyła komendę przez MQTT (rozdz. 10). Bramka:
1. odrzuca komendę starszą niż 30 s albo z powtórzonym `cmd_id`,
2. wysyła CMD i czeka na ACK (z ponowieniami jak w 8.2),
3. publikuje wynik.

ARM/DISARM zmieniają też flagę `ARMED` we wszystkich kolejnych ramkach bramki do tego węzła.

### 8.4 Wykrywanie zagłuszania

- **Bramka:** gdy nie odbiera ramki, co 100 ms mierzy RSSI kanału, na którym słucha. Tło to 10. percentyl próbek ze wszystkich kanałów z ostatnich ok. 10 minut. Zajętość jest liczona osobno dla każdego kanału, w czasie przebywania na nim (przy skakaniu zagłuszacz wąskopasmowy widać tylko w slotach "jego" kanału). Poziom wyższy od tła o 20 dB przez ponad 1 s takiego czasu, bez poprawnej ramki na tym kanale, daje alarm `jamming` z listą kanałów. Powrót wszystkich kanałów do tła (o 5 dB poniżej progu przez 2 s) daje `jamming_cleared`. Nasze ramki trwają ok. 9 ms, więc nie uruchamiają alarmu. W czasie alarmu tło jest zamrożone. Trwały wzrost tła o ponad 20 dB (np. nowe urządzenie przy antenie) daje więc alarm, który trwa do ręcznej oceny. To świadomy wybór: bezpieczny stan domyślny zamiast uczenia się zagłuszania jako "nowego tła".
- **Węzeł:** co 50 ms mierzy RSSI kanału i śledzi tło (średnia krocząca próbek bez pików). Poziom wyższy od tła o 20 dB przez ponad 1 s ustawia flagę `JAMMED` na 60 s od ostatniego wykrycia. Flaga trafia do bramki w każdej ramce, więc po odzyskaniu łącza centrala dowie się, że łącze było zagłuszane, nawet jeśli bramka nie wykryła tego sama (np. zagłuszanie lokalne przy czujniku). Przy skakaniu węzeł nie rozróżnia kanałów, więc flaga reaguje głównie na zagłuszanie szerokopasmowe.
- **Strażnik odbiornika (obie strony).** Automatyczne AGC układu SX1276 w trybie FSK ustawia wzmocnienie LNA przy wykryciu preambuły. Nie przywraca go ani restart bitem `RestartRx`, ani przejście w standby. Po jednej silnej ramce odbiornik zostawał na najmniejszym wzmocnieniu (G6), czyli był o ok. 48 dB mniej czuły, dopóki ktoś nie zapisał `RegLna`. Na sprzęcie dawało to tło −65 zamiast −95 dBm i fałszywe alarmy. To też wektor ataku: jedna silna ramka "ogłusza" odbiornik. Dlatego obie strony po każdej ramce restartują odbiornik z zapisem `RegLna = G1`. Strażnik sprawdza też przy pomiarach tła, czy LNA nie jest obniżone ani odbiór nie trwa podejrzanie długo (dwa kolejne pomiary), i w razie potrzeby restartuje odbiornik.
- **Strażnicy odbioru w bramce** (`radio/sx1276.py`, `receive`), restart odbiornika, gdy:
  - po wykryciu preambuły słowo synchronizacji nie przychodzi przez 4 ms (w prawdziwej ramce przychodzi po ok. 1 ms). Silny sygnał z kanału sąsiedniego wyzwalał wykrycie preambuły i zamrażał AGC/AFC, a odbiornik czekał na synchronizację bez końca. Uwolnił go dopiero strażnik pomiarów tła, po 100–200 ms. Na sprzęcie gubiło to kopie JOIN_REQ na właściwym kanale;
  - po słowie synchronizacji ramka nie kończy się w 20 ms (zepsuty bajt długości).

  Liczniki tych restartów są w statusie bramki (`radio`).

### 8.5 Skakanie po częstotliwościach

Cel: zagłuszacz wąskopasmowy (jeden kanał, np. tani nadajnik albo SDR nastrojony na 868,3 MHz) nie przerywa łącza, a bramka go wykrywa i wskazuje kanał. Skakanie włącza bramka (`RG_HOPPING=1`, domyślnie; `--no-hop` wyłącza). Węzeł dostosowuje się do flagi `RG_GF_HOP` w JOIN_ACK.

**Kanały i sloty.** Kanał `k` = 0..4 ma częstotliwość `868,3 MHz + (k − 2) × 100 kHz`. Czas sieci `t_net` [ms, uint32] liczy bramka od swojego startu. Slot `n = t_net / RG_HOP_SLOT_MS` (1 s). W slocie `n` cała sieć pracuje na kanale

```
kanał(n) = uint32_be( AES-128_{K_hop}( "RGHOP" ‖ n (4 B) ‖ 00 × 7 )[0..3] ) mod 5
```

Bez `K_hop` kolejności nie da się przewidzieć. Zgodność implementacji C i Pythona sprawdzają wektory `TV_HOP_*`.

**Synchronizacja.** Węzeł dostaje `t_net` w JOIN_ACK (rozdz. 5.3). Później każda przyjęta ramka bramki niesie `t_ms`, czyli czas sesji bramki, która wystartowała w chwili `t_net`. Czas sieci przy odbiorze to więc `t_net + t_ms + czas nadawania`. Węzeł koryguje swój zegar o różnicę, ale najwyżej o `RG_HOP_MAX_CORR_MS` (250 ms) na ramkę. Ramka opóźniona przez atakującego (nadal w oknie 2 s z rozdz. 7) przestawi zegar najwyżej o tyle.

**Tempo zegara.** Zegar węzła (oscylator RC MSI, bez kwarcu) spieszy się na naszej płytce o 0,9 %, czyli 45 ms na każde 5 s odpytywania. Sama korekta przesunięcia wystarcza, gdy dochodzi każde odpytanie. Po 2–3 zgubionych błąd przekracza margines slotu (100 ms) i węzeł słucha na złym kanale. Dlatego węzeł szacuje też tempo: po każdej ramce dodaje połowę zaobserwowanego błędu, przeliczonego na ppm. Tempo jest liczone tylko wtedy, gdy:
- odstęp między ramkami to co najmniej 1 slot;
- błąd mieści się w marginesie slotu (większy to zgubiona synchronizacja albo ramka opóźniona przez atakującego).

Tempo jest ograniczone do ±`RG_HOP_MAX_DRIFT_PPM` (2 %). Po kilku odpytaniach węzeł zna tempo z dokładnością do ok. 0,1 %, więc nawet 6 zgubionych odpytań z rzędu nie wyprowadza go poza margines. Testy: `test_hop.py`, `test_hopping_survives_clock_drift_and_lost_polls`, samotest czujnika.

**Okna nadawania.** Nikt nie nadaje bliżej granicy slotu niż `RG_HOP_GUARD_MS` (100 ms), bo druga strona może już słuchać na nowym kanale. Bramka nadaje w `[100, 800)` ms slotu, z zapasem `RG_HOP_REPLY_MS` na odpowiedź węzła w tym samym slocie. Węzeł nadaje w `[100, 900)` ms. Nadania spontaniczne (zdarzenia, STATUS otwierający sesję) czekają na okno, a odpowiedź poza oknem przepada i zastąpi ją kolejne odpytanie. Węzeł i bramka przestrajają odbiornik na granicy slotu.

**JOIN.** Seria na wszystkich kanałach i JOIN_ACK na kanale spotkań (rozdz. 5.5). Przy płytkach tuż obok siebie kopia z kanału sąsiedniego przecieka do odbiornika bramki i blokuje go do restartu. Dlatego:
- przerwa między kopiami (ok. 31 ms) jest dłuższa niż strażnicy odbioru bramki (4 ms bez synchronizacji, 20 ms ramki, rozdz. 8.4);
- bez tych strażników ginęła kopia na właściwym kanale.

**Wykrywanie zagłuszania** (rozdz. 8.4) liczy zajętość osobno dla każdego kanału, w czasie przebywania na nim. Alarm `jamming` podaje zagłuszane kanały, a status bramki zawiera listę `jammed_channels_mhz`.

**Czego skakanie nie daje (świadomie):**
- Odbiornik SDR obejmujący całe podpasmo (≥ 0,6 MHz, np. RTL-SDR, HackRF) nadal widzi każdą ramkę. Skakanie chroni dostępność, a nie poufność: tę daje AES-CCM.
- Zagłuszacz szerokopasmowy (całe 868,0–868,6 MHz) albo reaktywny (wykrywa nadawanie i od razu zagłusza ten kanał) nadal przerywa łącze. Wtedy działa nadzór (rozdz. 8.1) i alarmy `supervision_lost` / `jamming`.
- Skoki co 1 s to wolne skakanie (*slow frequency hopping*). Chroni przed zagłuszaczem stałokanałowym, ale nie przed śledzącym.
- Czas sieci jest 32-bitowy: co 49,7 dnia jeden slot jest krótszy, co może kosztować pojedynczą ramkę.

### 8.6 Odnowienie sesji

Węzeł wykonuje JOIN:
- po starcie,
- po utracie sesji (8.1),
- po komendzie REKEY,
- gdy wiek sesji przekroczy `RG_SESSION_MAX_AGE_S`.

Bramka po restarcie nie ma sesji i odrzuca ramki DATA. Węzeł wykryje to po braku odpytań i wykona JOIN w ciągu `3 × T_poll`.

## 9. Alarmy bramki

| Rodzaj | Kiedy |
|--------|-------|
| `supervision_lost` / `supervision_restored` | 8.1 |
| `jamming` / `jamming_cleared` | 8.4, 8.5 |
| `auth_failures` | co najmniej 5 ramek z błędnym MIC lub powtórzonych/spóźnionych od jednego adresu w ciągu minuty |
| `uid_mismatch` | JOIN z poprawnym kluczem, ale innym UID niż przypięty |

Alarmy ruchu (analiza impulsów) i sabotażu obudowy podnosi centrala na podstawie zdarzeń.

## 10. Kanał bramka–centrala (MQTT)

- **Transport:** MQTT 3.1.1 po TLS 1.3, port 8883. Obie strony uwierzytelniają się certyfikatami z CA projektu (`tools/gen_pki.py`).
- **Uprawnienia:** nazwą użytkownika jest CN certyfikatu, a ACL brokera ([central/broker/acl](../central/broker/acl)) ogranicza bramkę do jej tematów.
- **Wiadomości:** JSON w UTF-8, QoS 1. Każda wiadomość ma pole `"v": 1`.
- **Format danych:** czas zapisany jest w ISO 8601 UTC, a adres węzła jako 4 cyfry szesnastkowe, np. `"0001"`.

| Temat | Kierunek | Zawartość |
|-------|----------|-----------|
| `rg/v1/gw/{gw}/status` | bramka → centrala, retained | `{"v":1,"state":"online","ts","uptime_s","noise_floor_dbm","jamming","jammed_channels_mhz":[...],"hopping","radio":{"crc_errors","rx_restarts","frame_stuck","preamble_stuck"},"nodes":[...]}`. *Last Will*: `{"v":1,"state":"offline"}` |
| `rg/v1/gw/{gw}/node/{node}/event` | bramka → centrala | `{"v":1,"ts","event_id","kind":"pulses","pulses":[czasy ISO],"deltas_ms":[...],"via_poll":false,"rssi_dbm","flags":{...}}`, a dla obudowy `"kind":"tamper","opened":true` |
| `rg/v1/gw/{gw}/node/{node}/status` | bramka → centrala | `{"v":1,"ts","link":"ok\|lost\|joining","rssi_up_dbm","rssi_down_dbm","noise_floor_dbm","pulse_total","pending","uptime_s","session_age_s","flags":{...}}` |
| `rg/v1/gw/{gw}/alarm` | bramka → centrala | `{"v":1,"ts","kind","node","detail"}`, `kind` według rozdz. 9 |
| `rg/v1/gw/{gw}/cmd` | centrala → bramka | `{"v":1,"cmd_id","node","action":"arm\|disarm\|identify\|rekey","arg","issued_at"}` |
| `rg/v1/gw/{gw}/cmd/result` | bramka → centrala | `{"v":1,"cmd_id","status":"done\|rejected\|failed","detail"}` |

Bramka zamienia czasy z zegara sesji węzła na czas bezwzględny: `czas_bramki_przy_starcie_sesji + t_ms − offset`.

## 11. Budżet radiowy

| Wielkość | Wartość |
|----------|---------|
| Czas nadawania ramki | (5 + 3 + 1 + 44 + 2) B × 8 / 50 kb/s ≈ **8,8 ms** |
| Bramka, jeden węzeł, `T_poll` = 5 s | ok. 750 ramek/h ≈ 6,6 s/h = **0,18 %** cyklu pracy |
| Węzeł | ok. 720 odpowiedzi/h ≈ 0,18 % |
| Pojemność przy `T_poll` = 60 s | ok. 50 węzłów na bramkę i kanał (limit 1 % = 36 s/h po stronie bramki) |
| JOIN (seria 5 kopii) | 5 × 8,8 ms = 44 ms na próbę. Przy odstępach 2–30 s to pomijalne |

Cykl pracy 1 % liczy się dla całego podpasma 868,0–868,6 MHz, nie dla kanału, więc skakanie nie zwiększa dozwolonego czasu nadawania. Obie strony liczą go wspólnie dla wszystkich kanałów (wiadro żetonów: 10 ms na sekundę, pojemność 2 s).
