# Roller Guard: plan testów bezpieczeństwa

Dla zespołu testującego: co system ma wytrzymać i jak to sprawdzić. Model zagrożeń: [01-architektura.md](01-architektura.md), uruchomienie: [04-uruchomienie.md](04-uruchomienie.md).

## 1. Założenia

**Atakujący:** zespół z SDR (HackRF, RTL-SDR, USRP) i nadajnikiem 868 MHz w zasięgu, z dostępem do sieci LAN, bez znajomości kluczy. Fizyczny dostęp do czujnika to osobna kategoria (4.5).

Projekt jest jawny (kod, protokół, parametry radia). Bezpieczeństwo opiera się tylko na kluczach w `secrets/`.

## 2. Dane do odbioru SDR

| Parametr | Wartość |
|----------|---------|
| Kanały | 868,1–868,5 MHz co 100 kHz, zmiana co 1 s. Odbiornik o paśmie ≥ 0,6 MHz na 868,3 MHz widzi wszystkie |
| Modulacja | 2-FSK, 50 kb/s, dewiacja ±25 kHz |
| Preambuła / sync | 5 × `0xAA`, `C1 94 C1` |
| Pakiet | bajt długości (44), 44 B ramki, CRC-16 CCITT; wybielanie PN9 (SX1276) obejmuje bajt długości, dane i CRC |
| Ramka | 12 B jawnego nagłówka, 24 B szyfrogramu, 8 B MIC ([02-protokol.md](02-protokol.md), rozdz. 4) |
| Ruch | co 5 s POLL i STATUS (ok. 30 ms później); zdarzenia po B1/B2; JOIN po starcie czujnika |

Przydatne narzędzia: Universal Radio Hacker (dekoder: `gateway/measurements/urh_sx1276.py`), GNU Radio, `rfcat`.

## 3. Gdzie widać wynik

| Źródło | Co pokazuje |
|--------|-------------|
| Panel | alarmy, zdarzenia, stan bramki i czujników, wyniki komend |
| `journalctl -u roller-guard-gateway -f` | `ALARM <rodzaj>`, `odrzucona ramka: <przyczyna>`, JOIN, komendy |
| Konsola czujnika, przycisk B3 | sesja, kanał, liczniki radia i odrzuconych ramek według przyczyny |
| MQTT `rg/v1/gw/gw-01/status` | tło RF, `jamming`, kanały, liczniki odbiornika |

Alarmy bramki: `supervision_lost` / `supervision_restored`, `jamming` / `jamming_cleared`, `auth_failures`, `uid_mismatch`. Alarmy centrali: `intrusion_fast` (≥ 3 impulsy w 2 s), `intrusion_slow` (≥ 6 w 60 s), `local_alarm`, `tamper` / `tamper_closed`, `gateway_offline` / `gateway_online`.

## 4. Przypadki testowe

Inny wynik niż oczekiwany to znalezisko.

### 4.1 Poufność

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T1 | Nagranie i demodulacja ruchu | jawny tylko nagłówek; typ, impulsy, uzbrojenie i komendy zaszyfrowane |
| T2 | Odróżnienie alarmu od STATUS | niemożliwe: wszystkie ramki mają 44 B. Widoczny pozostaje moment nadania |

### 4.2 Integralność i powtórzenia

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T3 | Powtórzenie ramki DATA | odrzucona (`ReplayError`); ≥ 5 w minutę daje `auth_failures` |
| T4 | Powtórzenie ramki ze starej sesji | odrzucona (inny `sid` lub klucz) |
| T5 | Zmiana bitu ramki (poza `ttl`) | odrzucona (`AuthError`) |
| T6 | Fałszywy POLL, ACK lub komenda do czujnika | czujnik odrzuca, stan bez zmian |
| T7 | RollJam: zagłuszenie przy bramce, nagranie, odtworzenie po > 2 s | odrzucona jako spóźniona (`StaleError`); zdarzenie dochodzi z oryginalnym czasem |
| T8 | Powtórzenie JOIN_REQ | `powtórzony JOIN_REQ`, działająca sesja nie jest zrywana |
| T9 | Powtórzenie JOIN_ACK | odrzucony (echo `nonce_n` nie pasuje) |
| T10 | JOIN_REQ z innym kluczem | odrzucony, przy serii `auth_failures` |
| T11 | Fuzzing: zła długość, obcy `net_id`, zła wersja, `ttl > 2`, losowe bajty | odrzucane przed kryptografią, bez awarii |

### 4.3 Zagłuszanie

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T12 | Zagłuszanie jednego kanału, skakanie włączone | łącze działa, alarm `jamming` z kanałem |
| T13 | To samo przy `RG_HOPPING=0` | po 15–20 s `supervision_lost` i `jamming` |
| T14 | Zagłuszanie całego podpasma | `jamming` po 1–3 s, `supervision_lost` po 15–20 s; po końcu JOIN i zaległe zdarzenia |
| T15 | Zagłuszanie tylko zdarzeń | zdarzenie dochodzi w odpowiedzi na POLL |
| T16 | Jedna silna ramka przy antenie bramki | brak trwałego skutku, tło wraca do ok. −95 dBm |
| T17 | Zalew śmieciowymi ramkami | bramka nie odpowiada na nic nieuwierzytelnionego |

### 4.4 Sieć i panel

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T18 | Broker bez certyfikatu, z obcym certyfikatem, bramka do cudzych tematów | odrzucone (`uv run tools/check_broker.py`) |
| T19 | Wstrzyknięcie lub powtórzenie komendy w MQTT | bez certyfikatu backendu niemożliwe; powtórzony `cmd_id` lub komenda starsza niż 30 s odrzucona |
| T20 | Zgadywanie hasła panelu | po 5 próbach z jednego IP blokada na 5 min |
| T21 | Ciasteczka, CSRF, XSS, osadzenie w ramce | `HttpOnly`, `Secure`, `SameSite=Strict`; CSP, HSTS, `X-Frame-Options: DENY` |
| T22 | Skan portów | RPi: tylko 22; centrala: 8883 i 443 |
| T23 | Odcięcie bramki | `gateway_offline` w ciągu kilkudziesięciu sekund |

### 4.5 Dostęp fizyczny

| ID | Test | Oczekiwany wynik |
|----|------|------------------|
| T24 | Otwarcie obudowy (B2) | alarm `tamper` |
| T25 | Odłączenie czujnika | `supervision_lost` po 15–20 s |
| T26 | Odczyt Flash przez SWD | **obecnie możliwy** (RDP wyłączone): klucze tego czujnika i `K_hop` |
| T27 | Ten sam firmware na innej płytce | `uid_mismatch` (przy przypiętym UID) |

## 5. Znane ograniczenia

Nie trzeba ich zgłaszać jako odkryć, chyba że testy pokażą coś więcej.

- Skakanie chroni dostępność, nie poufność. Zagłuszacz szerokopasmowy przerywa łącze; wtedy działają alarmy.
- `K_hop` jest wspólny dla instalacji.
- RDP na czujniku jest wyłączone (T26).
- Bramka przechowuje klucze czujników (`/etc/roller-guard/nodes.json`, 0600). Root na RPi = klucze.
- Moment nadania zdarzenia jest widoczny (T2).
- Trwały wzrost tła o ponad 20 dB daje alarm do ręcznej oceny.
- Jedna bramka: zagłuszenie jej odbiornika wyłącza odbiór całej instalacji (wykrywane, nie zapobiegane).
- Pomiary łącza pokazały, że odbiornik dekoduje ramki nadawane na kanale sąsiednim, jeśli mają ten sam format ([06-pomiary-lacza.md](06-pomiary-lacza.md)). Takie ramki są odrzucane, ale zajmują odbiornik.
- Wyniki testów zagłuszania zależą od odległości: zapisujcie ją w raporcie.

## 6. Testy wykonane przez autorów

| Zakres | Wynik |
|--------|-------|
| `gateway`: `uv run pytest` | 190 testów: protokół, wektory, skakanie z dryfem zegara, wykrywanie zagłuszania, strażnicy odbiornika, bramka w symulowanym eterze (powtórzenia, RollJam, bit-flip, fałszywy JOIN, zagłuszanie, restart czujnika, komendy) oraz kod pomiarowy |
| `central/backend`: `uv run pytest` | 18 testów: MQTT, analiza impulsów, alarmy, logowanie, API |
| Samotest czujnika | 25/25: RFC 3610, RFC 4231, TRNG, zgodność z bramką, zmiana każdego bajtu, RollJam |
| `tools/check_broker.py` | mTLS i ACL brokera |
| Przebieg 45 min na sprzęcie ze skakaniem | 471 odpytań, 0 utrat nadzoru, 0 ponownych JOIN, 0 odrzuconych ramek, 0 błędów CRC |
| Testy ręczne w tym przebiegu | 35 zdarzeń (B1, B2): wszystkie potwierdzone, 30 za pierwszym razem, 5 po jednym ponowieniu. Komendy z panelu: wszystkie potwierdzone. Odłączenie czujnika: `supervision_lost` po 18 s, po włączeniu JOIN po 1,6 s |
| Odbiór JOIN_REQ na kanale 1, płytki obok siebie | bez strażnika preambuły 0 z 27 serii, ze strażnikiem 27 z 27 |
