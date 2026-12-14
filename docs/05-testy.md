# Roller Guard: plan testów bezpieczeństwa

> Dla zespołu testującego (etapy 6b–11). Opisuje, co system ma wytrzymać, jak to sprawdzić i gdzie widać wynik. Model zagrożeń: [01-architektura.md](01-architektura.md) rozdz. 5. Uruchomienie: [04-uruchomienie.md](04-uruchomienie.md).

## 1. Zakres i założenia

**System:** czujnik (Nucleo) ↔ radio 868 MHz ↔ bramka (RPi) ↔ MQTT/TLS ↔ centrala (broker, backend, panel).

**Atakujący, przed którym system ma się bronić:** zespół z SDR (HackRF, RTL-SDR, USRP) i dowolnym nadajnikiem 868 MHz w zasięgu, z dostępem do sieci LAN bramki i centrali, bez znajomości kluczy. Fizyczny dostęp do czujnika jest w zakresie jako osobna kategoria (rozdz. 4.5).

**Zasada Kerckhoffsa:** cały projekt jest jawny (kod, protokół, parametry radia). Bezpieczeństwo opiera się wyłącznie na kluczach w `secrets/`. Zakładamy, że testujący znają ten dokument i [02-protokol.md](02-protokol.md).

## 2. Dane do odbioru SDR

| Parametr | Wartość |
|----------|---------|
| Kanały | 868,1 / 868,2 / 868,3 / 868,4 / 868,5 MHz. Przy skakaniu (domyślnie) kanał zmienia się co 1 s. Odbiornik o paśmie ≥ 0,6 MHz wyśrodkowany na 868,3 MHz widzi wszystkie |
| Modulacja | 2-FSK, 50 kb/s, dewiacja ±25 kHz |
| Preambuła / sync | 5 × `0xAA`, słowo synchronizacji `C1 94 C1` |
| Pakiet | bajt długości (zawsze 44), 44 B ramki, CRC-16 CCITT. **Wybielanie danych** (PN9, standard SX1276) obejmuje bajt długości, dane i CRC |
| Ramka | 12 B nagłówka jawnego: wersja i klasa, `net_id` `0x5A`, `src`, `dst`, `fcnt`, `sid`, `ttl`. Dalej 24 B szyfrogramu (AES-128-CCM) i 8 B MIC. Układ: [02-protokol.md](02-protokol.md) rozdz. 4 |
| Ruch typowy | co 5 s POLL (bramka → czujnik) i STATUS (odpowiedź po ok. 30 ms). Zdarzenia po naciśnięciu B1/B2. JOIN po starcie czujnika: seria 5 kopii co 40 ms, potem JOIN_ACK na 868,3 MHz |

Narzędzia, które sprawdzą się do demodulacji i nadawania: Universal Radio Hacker (URH), GNU Radio (`gr-digital`), `rfcat` (Yard Stick One, nadaje FSK w 868 MHz).

## 3. Jak obserwować system

| Źródło | Co pokazuje |
|--------|-------------|
| Panel (`https://<centrala>`) | alarmy (z ważnością), zdarzenia z werdyktem analizy, stan bramki i czujników, wynik komend |
| Log bramki: `journalctl -u roller-guard-gateway -f` (`RG_LOG_LEVEL=DEBUG`: każda ramka i pomiar tła) | `ALARM <rodzaj>`, `odrzucona ramka: <przyczyna>`, JOIN, potwierdzenia sesji, komendy |
| Konsola czujnika (115200 8N1), przycisk B3 | sesja, kanał i korekta zegara sieci, liczniki radia (CRC, restarty odbiornika, limit 1 %), **liczniki odrzuconych ramek według przyczyny**: auth, replay, stale, session, message, inne |
| Status bramki w MQTT (retained, temat `rg/v1/gw/gw-01/status`) | tło RF, `jamming`, `jammed_channels_mhz`, `hopping`, liczniki odbiornika `radio` (błędy CRC, restarty strażników), stan czujników |

Alarmy bramki: `supervision_lost` / `supervision_restored`, `jamming` / `jamming_cleared`, `auth_failures` (≥ 5 odrzuceń od jednego adresu w minutę), `uid_mismatch`. Alarmy centrali: `intrusion_fast` (≥ 3 impulsy w 2 s), `intrusion_slow` (≥ 6 w 60 s), `local_alarm`, `tamper` / `tamper_closed`, `gateway_offline` / `gateway_online`.

## 4. Przypadki testowe

Kolumna **Oczekiwany wynik** opisuje zachowanie, które uważamy za poprawne. Inny wynik to znalezisko.

### 4.1 Poufność i analiza ruchu

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T1 | Nagranie ruchu SDR, demodulacja, próba odczytania treści | jawny tylko nagłówek (adresy, liczniki, `sid`). Typ wiadomości, impulsy, stan uzbrojenia i komendy są zaszyfrowane |
| T2 | Odróżnienie alarmu od zwykłego STATUS po długości lub wyglądzie ramki | niemożliwe: wszystkie ramki mają 44 B, typ jest w szyfrogramie. Ryzyko resztkowe: moment nadania (zdarzenie spontaniczne poza rytmem odpytywania) |

### 4.2 Integralność, podszywanie, powtórzenia

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T3 | Powtórzenie nagranej ramki DATA czujnika (ta sama sesja) | odrzucona (`fcnt`): log `ReplayError`. Seria ≥ 5 w minutę daje alarm `auth_failures`. Zdarzenie nie powtarza się w panelu |
| T4 | Powtórzenie ramki z poprzedniej sesji (po resecie czujnika) | odrzucona: inny `sid` albo klucz sesji |
| T5 | Zmiana dowolnego bitu ramki (poza `ttl`) i nadanie | odrzucona (MIC): log `AuthError`, liczniki auth. Seria daje `auth_failures` |
| T6 | Sfałszowany POLL, ACK lub komenda do czujnika (np. DISARM) | czujnik odrzuca (MIC). Licznik auth w B3, stan uzbrojenia bez zmian |
| T7 | **RollJam:** zagłuszenie czujnika przy odbiorniku bramki w chwili zdarzenia, nagranie ramki, odtworzenie po > 2 s | odtworzona ramka odrzucona jako spóźniona (`StaleError`, licznik stale). Czujnik ponawia, a zdarzenie dochodzi z oryginalnym czasem (ponowienie albo odpowiedź na POLL) |
| T8 | Powtórzenie nagranego JOIN_REQ | bramka: `powtórzony JOIN_REQ`. Działająca sesja **nie jest zrywana**, a sesja oczekująca z powtórzenia wygasa po 60 s bez potwierdzenia |
| T9 | Powtórzenie nagranego JOIN_ACK do czujnika w trakcie jego JOIN | odrzucony: echo `nonce_n` nie pasuje do bieżącego żądania |
| T10 | JOIN_REQ z własnym kluczem albo zmienioną treścią | odrzucony (MIC), alarm `auth_failures` przy serii |
| T11 | Fuzzing: ramki o innej długości, obcy `net_id`, zła wersja/klasa, `ttl > 2`, losowe bajty | odrzucane przed kryptografią, bez awarii bramki i czujnika (usługa działa, czujnik odpowiada na POLL) |

### 4.3 Dostępność (zagłuszanie)

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T12 | Ciągłe zagłuszanie **jednego kanału** (np. nośna albo szum na 868,3 MHz), skakanie włączone | łącze działa dalej (pojedyncze ramki giną, odpytania przechodzą na pozostałych kanałach), alarm `jamming` z kanałem `868.3` w opisie |
| T13 | To samo przy `RG_HOPPING=0` | po 15–20 s `supervision_lost` i `jamming`. Porównanie z T12 pokazuje wartość skakania |
| T14 | Zagłuszanie **całego podpasma** 868,0–868,6 MHz | `jamming` po ok. 1–3 s, `supervision_lost` po 15–20 s. Po końcu zagłuszania: JOIN, `supervision_restored`, zaległe zdarzenia dochodzą z czasami z chwili wystąpienia |
| T15 | Zagłuszanie reaktywne/selektywne: tylko gdy czujnik nadaje zdarzenie (B1) | zdarzenie dochodzi w odpowiedzi na najbliższe POLL. Jeśli zagłuszane są także odpowiedzi, przypadek T14 |
| T16 | Jedna silna ramka (dowolna treść) tuż przy antenie odbiornika | brak trwałego skutku: odbiornik jest restartowany z pełnym wzmocnieniem (strażnik LNA). Tło w logu bramki wraca do ok. −95 dBm |
| T17 | Zalew poprawnie zmodulowanymi śmieciami (wyczerpanie zasobów, wymuszanie odpowiedzi) | bramka nie odpowiada na nic, czego nie uwierzytelni, więc nie ma wzmocnienia ruchu. Cykl pracy bramki bez zmian |

### 4.4 Kanał bramka–centrala i panel

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T18 | Połączenie z brokerem (8883) bez certyfikatu klienta, z certyfikatem spoza CA, z certyfikatem bramki do cudzych tematów | odrzucone. Automatycznie: `uv run tools/check_broker.py` |
| T19 | Wstrzyknięcie / powtórzenie komendy w MQTT | bez certyfikatu backendu nie da się publikować komend (ACL). Powtórzona komenda (ten sam `cmd_id`) albo starsza niż 30 s jest odrzucana przez bramkę |
| T20 | Zgadywanie hasła panelu | po 5 nieudanych próbach z jednego IP blokada na 5 min. Hasła: argon2id |
| T21 | Sesja panelu: przejęcie ciasteczka, CSRF, XSS, osadzenie w ramce | ciasteczko `HttpOnly`, `Secure`, `SameSite=Strict`, w bazie tylko skrót tokenu. Nagłówki CSP, HSTS, `X-Frame-Options: DENY` |
| T22 | Skan portów RPi i centrali | RPi: tylko 22 (SSH). Centrala: 8883 i 443, backend niedostępny z zewnątrz |
| T23 | Odcięcie bramki od sieci / wyłączenie | `gateway_offline` (Last Will) w panelu w ciągu kilkudziesięciu sekund (keepalive MQTT) |

### 4.5 Dostęp fizyczny do czujnika

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T24 | Otwarcie obudowy (B2) | zdarzenie TAMPER, alarm `tamper` |
| T25 | Odłączenie zasilania, wyjęcie czujnika | `supervision_lost` po 15–20 s |
| T26 | Odczyt flash przez SWD | **obecnie możliwy** (brak RDP, rozdz. 5). Skutek: `K_node` tego czujnika i `K_hop` sieci. Inne czujniki mają własne `K_node` |
| T27 | Wgranie tego samego firmware (z kluczem) na inną płytkę | bramka odrzuca JOIN i zgłasza `uid_mismatch` (przy przypiętym UID) |

## 5. Znane ograniczenia i ryzyka resztkowe

Opisujemy je wprost, żeby nie zgłaszać ich jako odkryć, chyba że testy pokażą coś więcej.

- **Skakanie chroni dostępność, nie poufność.** Odbiornik SDR obejmujący całe podpasmo widzi każdą ramkę. Skoki są wolne (1 s), więc zagłuszacz śledzący albo szerokopasmowy przerywa łącze. Wtedy działa nadzór i alarmy (T14).
- **`K_hop` jest wspólny dla instalacji.** Wydobycie go z jednego czujnika pozwala przewidywać kanały, ale nie czytać ani podrabiać ramek.
- **Brak RDP na czujniku** (T26). W rozwoju: RDP poziom 1 i klucze owinięte kluczem sprzętowym (SAES/DHUK).
- **Bramka przechowuje klucze czujników** (`/etc/roller-guard/nodes.json`, 0600, konto `rg-gw`). Przejęcie roota RPi to przejęcie kluczy.
- **Analiza ruchu:** moment nadania zdarzenia jest widoczny (T2).
- **Czas sieci 32-bitowy:** co 49,7 dnia jeden krótszy slot, możliwa pojedyncza zgubiona ramka.
- **Trwały wzrost tła o ponad 20 dB** daje alarm `jamming`, który trwa do ręcznej oceny (świadomie: tło nie uczy się zagłuszania).
- **Jedna bramka:** zagłuszenie jej odbiornika wyłącza odbiór z całej instalacji (wykrywane, nie zapobiegane).
- **Stanowisko testowe:** płytki położone obok siebie są w nasyceniu (RSSI 0 dBm). Wyniki testów zagłuszania zależą od odległości, więc zapisujcie ją w raporcie.

## 6. Testy wykonane przez nas

| Zakres | Wynik |
|--------|-------|
| `gateway`: `uv run pytest` | 181 testów: protokół, wektory, skakanie, zegar sieci z dryfem 0,9 % i zgubionymi odpytaniami, detektor zagłuszania, strażnicy odbiornika SX1276 (na symulowanych rejestrach) i bramka w symulowanym eterze. 15 scenariuszy (powtórzenia, RollJam, bit-flip, fałszywy JOIN, zagłuszanie, restart czujnika, komendy, kanał stratny) w dwóch trybach: ze skakaniem i bez |
| `central/backend`: `uv run pytest` | 18 testów: walidacja MQTT, analiza impulsów, alarmy, logowanie i limit prób, API |
| Samotest czujnika na płytce | 25/25: RFC 3610 (AES-CCM), RFC 4231 (HMAC), TRNG, zgodność JOIN/sesji/kanałów z bramką, zmiana każdego bajtu, RollJam |
| Radio na sprzęcie (czujnik ↔ RPi ↔ centrala) | kilkuminutowe przebiegi: JOIN w pierwszej lub drugiej serii, 100 % odpowiedzi na POLL, ze skakaniem i bez. Tło ok. −92 dBm, bez fałszywych alarmów. Przebieg długi: zob. niżej |
| **Przebieg 45 min ze skakaniem, po wszystkich poprawkach (14.12, 16:46–17:31)**, płytki blisko siebie (RSSI −4…−29 dBm) | 40 min bez ingerencji w łącze: **471 odpytań obsłużonych, 0 utrat nadzoru, 0 ponownych JOIN, 0 odrzuconych ramek, 0 błędów CRC**. Korekta zegara sieci po pierwszej minucie: −6…+4 ms na odpytanie (przed szacowaniem tempa: stale −45 ms). Odbiór POLL w fazie slotu 109–768 ms (okno 100–800 ms). JOIN po starcie w pierwszej serii |
| Testy ręczne w tym przebiegu (przyciski, panel, kabel) | 35 zdarzeń (B1: pojedyncze impulsy, serie 3–6 impulsów; B2: TAMPER otwarta/zamknięta): wszystkie potwierdzone ACK, 30 za pierwszym nadaniem (ACK ok. 48 ms po ramce), 5 po jednym ponowieniu (< 1 s). Alarm lokalny przy 3 impulsach w 2 s tylko w stanie uzbrojonym. Komendy z panelu DISARM, ARM, IDENTIFY ×2: wszystkie potwierdzone (47–242 ms). Odłączenie zasilania czujnika: `supervision_lost` po 18 s, po włączeniu JOIN po 1,6 s i `supervision_restored` |
| Przebieg 5 h ze skakaniem (przed poprawkami, 14.12 w nocy) | 20 utrat nadzoru i 65 JOIN. Przyczyny (wszystkie poprawione):<br>1. wyścig czasu w pętli czujnika: ramka odebrana po odczycie `now` dawała przekręcenie licznika i fałszywą utratę nadzoru;<br>2. dryf zegara czujnika +0,9 %: po 2–3 zgubionych odpytaniach węzeł wychodził poza margines slotu (poprawka: szacowanie tempa, rozdz. 8.5 w 02);<br>3. odbiornik bramki blokował się na kopii JOIN_REQ z kanału sąsiedniego: po utracie łącza JOIN udawał się dopiero po kilku seriach (do 64 s) |
| Zdarzenia z przycisków przy skakaniu (przed poprawką ACK) | wszystkie EVENT/TAMPER dotarły do bramki przy pierwszym nadaniu, ale ACK wysłane natychmiast ginęły. Czujnik ponawiał i dostarczał zdarzenia przez POLL, z opóźnieniem do ok. 20 s. Bramka nadała w sesji 128 ramek, czujnik odebrał 102 (odpytania wszystkie) |
| Opóźnienie odpowiedzi bramki (JOIN_ACK bez skakania, czujnik restartowany co 8 s) | po 2 ms od ramki czujnika: 7 z 11 JOIN_ACK odebranych; po 30 ms: 8 z 8. Stąd `RG_REPLY_DELAY_MS` = 30 ms dla ACK |
| Odbiór kopii JOIN_REQ przez bramkę na stałym kanale, płytki obok siebie (`gateway/scripts/rx_probe.py`, czujnik restartowany co 10 s) | kanał 1, bez strażnika preambuły: **0 z 27** serii. Ze strażnikiem (4 ms): **27 z 27**. Kanały 0, 2, 3, 4 ze strażnikiem: po 12 z 12. Bez błędów CRC; ok. 5 restartów odbiornika na serię (kopie na pozostałych kanałach) |
| `tools/check_broker.py` | mTLS i ACL brokera |
