# Roller Guard: architektura

Temat 3: **linkowy czujnik otwarcia rolet**. Rozwijanie linki daje ciąg impulsów. Czujnik przesyła je przez radio do bramki, a bramka do centrali, która je analizuje i podnosi alarmy. Najważniejszy cel: łącze radiowe odporne na podsłuch, podszywanie się i powtórzenie ramek. Zagłuszenia nie da się zablokować, ale **nie może ono przejść niezauważone**.

## 1. Wymagania

| ID | Wymaganie | Źródło |
|----|-----------|--------|
| W1 | Wiele czujników, system skalowalny | temat |
| W2 | Impulsy przesyłane do centrali i tam analizowane | temat |
| W3 | Ochrona przed nieautoryzowanym dostępem i sabotażem, zwłaszcza w radiu | temat |
| W4 | Uwierzytelnienie, integralność i poufność: czujnik–bramka i bramka–centrala | etap 4 |
| W5 | Plan dystrybucji i przechowywania kluczy | etap 4 |
| W6 | Co najmniej 2 mechanizmy bezpieczeństwa MCU | etap 4 |
| W7 | Własny protokół radiowy | etap 5 |
| W8 | Instrukcja uruchomienia dla innego zespołu | etap 6b |
| W9 | Podpasmo 868,0–868,6 MHz: 25 mW ERP, czas nadawania ≤ 1 % | ETSI EN 300 220 |
| W10 | Centrala lokalnie, z możliwością przeniesienia do Google Cloud | zespół |

## 2. Elementy systemu

```mermaid
flowchart LR
    N1["Czujnik<br/>Nucleo-U545RE + nakładka PW"]
    NX["kolejne czujniki"]
    GW["Bramka<br/>Raspberry Pi + RFM95"]
    subgraph CENTRAL["Centrala (Docker Compose)"]
        BR["Broker MQTT<br/>Mosquitto"]
        BE["Backend<br/>FastAPI"]
        DB[("SQLite")]
        FE["Panel<br/>Caddy, HTTPS"]
    end
    OP(["Operator"])
    N1 <-->|"868,1–868,5 MHz, AES-128-CCM"| GW
    NX -.-> GW
    GW <-->|"MQTT, TLS 1.3, certyfikaty obu stron"| BR
    BR <--> BE
    BE --- DB
    FE <-->|"REST + WebSocket"| BE
    OP <-->|"HTTPS + logowanie"| FE
```

| Element | Sprzęt | Zadania |
|---------|--------|---------|
| **Czujnik** | Nucleo-U545RE + nakładka PW (RFM95, B1–B3, LED1–5) | B1: impuls z linki, B2: styk obudowy. Lokalna logika „3 impulsy w 2 s”, bufor zdarzeń, szyfrowanie, odpowiedzi na odpytywanie, wykrywanie zagłuszania |
| **Bramka** | Raspberry Pi + RFM95 | Rejestr czujników i kluczy, sesje, potwierdzenia, odpytywanie (nadzór), pomiar tła RF, przekazywanie do MQTT. Sama podnosi alarmy łącza (zagłuszanie, utrata nadzoru). Impulsów nie analizuje |
| **Centrala** | laptop (docelowo GCP) | Broker MQTT, backend (analiza impulsów, alarmy, historia, API), panel operatora z komendami do czujników |

## 3. Najważniejsze decyzje

**Gwiazda zamiast mesh.** Zakłócacz przy bramce i tak ją oślepia, niezależnie od drogi ramki, a mesh dokłada ataki na routing i zajmuje więcej czasu nadawania. Bramka odpytuje każdy czujnik, a brak odpowiedzi kończy się alarmem. Ramka ma pole `ttl`, więc przekaźnik można dodać później bez zmiany formatu.

**FSK 50 kb/s, 5 kanałów.** Ramka trwa ok. 9 ms, więc przy limicie 1 % można często odpytywać, a od tego zależy czas wykrycia sabotażu. LoRa nadawałaby ok. 10 razy dłużej. Parametry radia są tylko w [common/radio_params.h](../common/radio_params.h). Modulacja jest jawna: atakujący z SDR i tak rozpozna ją w kilka sekund.

**AES-128-CCM.** Szyfrowanie i uwierzytelnienie jednym kluczem (jak w Zigbee i BLE), znacznik 8 B. Każdy czujnik ma własny klucz `K_node`. Przy każdym starcie czujnika (JOIN) obie strony ustalają nowy klucz sesji `K_s` (HMAC-SHA256 z dwóch losowych liczb). Dzięki temu:
- liczniki ramek startują od zera bez zapisu do Flash,
- nagrania sprzed restartu przestają działać,
- czujnik sprawdza, że rozmawia z prawdziwą bramką.

Nagłówek jest jawny, ale uwierzytelniony. Typ wiadomości jest zaszyfrowany, a każda ramka ma 44 B, więc z zewnątrz nie da się odróżnić alarmu od zwykłej odpowiedzi.

**Ochrona przed powtórzeniem:**

| Mechanizm | Przed czym chroni |
|-----------|-------------------|
| licznik ramek `fcnt` (tylko rosnący, w nonce CCM) | powtórzenie ramki w sesji |
| nowa sesja przy każdym JOIN | powtórzenie ramki ze starej sesji |
| czas sesji w każdej ramce, okno ±2 s | „zagłusz, nagraj, odtwórz później” (RollJam) |
| odpowiedź zawiera `fcnt` odpytania | podstawienie starej odpowiedzi |
| nowa sesja co 24 h | rotacja klucza |

**Zagłuszanie: wykryć i zgłosić:**
1. Bramka odpytuje każdy czujnik co 5 s. Trzy braki odpowiedzi z rzędu dają alarm `supervision_lost`.
2. Bramka mierzy tło RF. Poziom o 20 dB wyższy przez ponad 1 s daje alarm `jamming`.
3. Czujnik też wykrywa zagłuszanie i zgłasza je flagą w ramkach.
4. Niepotwierdzone zdarzenie czujnik wysyła ponownie w odpowiedzi na odpytanie. Zagłuszanie samych alarmów nic więc nie da.
5. Skakanie po 5 kanałach co 1 s według tajnej sekwencji (`K_hop`). Zagłuszacz jednokanałowy nie przerywa łącza.

Wynik: każde skuteczne zagłuszenie kończy się alarmem najpóźniej po 15–20 s.

**Bez własnej korekcji błędów.** Ramki są krótkie, a zagłuszanie niszczy całą ramkę. Ponowienie z losowym odstępem jest tańsze.

**Bez podpisów w radiu.** Podpis ECDSA (64 B) jest dłuższy niż cała ramka. Certyfikaty są w kanale bramka–centrala (mTLS).

**Bramka kończy kryptografię radiową.** Potwierdzenia wychodzą od razu z bramki. Do centrali bramka sama nawiązuje połączenie MQTT po TLS 1.3 z certyfikatami obu stron i niczego nie nasłuchuje. Kosztem jest przechowywanie kluczy czujników na bramce (plik 0600, osobne konto usługi).

**Mechanizmy bezpieczeństwa MCU (STM32U545):**

| Mechanizm | Użycie |
|-----------|--------|
| TRNG | losowe liczby w JOIN, odstępy ponowień |
| AES | AES-128-CCM ramek |
| HASH | HMAC-SHA256 przy wyznaczaniu klucza sesji |
| UID | tożsamość płytki, sprawdzana przez bramkę w JOIN |
| RDP poziom 1 | blokada odczytu Flash przez SWD (opcja, obecnie wyłączona) |

**Centrala w kontenerach.** Broker, backend i panel są opisane jednym plikiem Docker Compose. Ten sam plik działa na laptopie i na maszynie w GCP. Konfiguracja wyłącznie przez zmienne środowiskowe, sekrety poza obrazami i repozytorium. Baza SQLite przez SQLAlchemy (przejście na PostgreSQL to zmiana `DATABASE_URL`). Panel: React + Vite + TypeScript za serwerem Caddy.

## 4. Model zagrożeń

**Atakujący:** zespół z SDR (HackRF, RTL-SDR) w zasięgu radia, z dostępem do sieci LAN, ewentualnie z fizycznym dostępem do czujnika.

| # | Zagrożenie | Przeciwdziałanie |
|---|-----------|------------------|
| Z1 | Podsłuch treści | AES-CCM |
| Z2 | Analiza ruchu | szyfrowany typ, stała długość ramek (widoczny pozostaje moment nadania) |
| Z3 | Podszycie się pod czujnik | MIC, klucz osobny dla każdego czujnika |
| Z4 | Podszycie się pod bramkę | wzajemne uwierzytelnienie w JOIN, MIC |
| Z5 | Modyfikacja ramki | MIC |
| Z6 | Powtórzenie ramki | `fcnt` i sesje |
| Z7 | Zagłuszenie, nagranie i odtworzenie później | czas sesji, okno ±2 s |
| Z8 | Powtórzenie JOIN_REQ | stara sesja działa do potwierdzenia nowej, limit częstości |
| Z9 | Zagłuszanie ciągłe | nadzór i pomiar tła → alarm |
| Z9a | Zagłuszanie jednego kanału | skakanie po 5 kanałach, wykrywanie osobno dla każdego kanału |
| Z9b | „Ogłuszenie” odbiornika jedną silną ramką | restart odbiornika z pełnym wzmocnieniem po każdej ramce |
| Z10 | Zagłuszanie tylko alarmów | stała długość, szyfrowany typ, zdarzenia powtarzane w odpowiedziach |
| Z11 | Wymuszanie ponowień | limit prób, rosnące odstępy, licznik czasu nadawania |
| Z12 | Otwarcie obudowy | styk B2 → zdarzenie TAMPER |
| Z13 | Usunięcie czujnika | nadzór |
| Z14 | Odczyt klucza przez SWD | klucz osobny dla każdego czujnika, RDP (opcja) |
| Z15 | Klonowanie czujnika | UID sprawdzany w JOIN |
| Z16 | Fałszywa bramka lub broker | mTLS z własnym CA, ACL według CN |
| Z17 | Wyłączenie bramki | Last Will MQTT → alarm w centrali |
| Z18 | Wstrzyknięcie komendy przez broker | ACL, `cmd_id`, czas ważności komendy |
| Z19 | Dostęp do panelu | HTTPS, logowanie (argon2), limit prób |
| Z20 | Atak sieciowy na RPi lub centralę | bramka bez portów przychodzących, SSH na klucze, tylko porty 8883 i 443 |
| Z21 | Wyciek sekretów | sekrety poza repozytorium i obrazami |
| Z22 | Zniekształcone ramki (fuzzing) | walidacja przed odszyfrowaniem |
| Z23 | Wymuszenie starszej wersji protokołu | wersja w uwierzytelnionym nagłówku i w tematach MQTT |

## 5. Struktura repozytorium

```text
common/          stałe wspólne dla C i Pythona, wektory testowe
node/firmware/   czujnik: apps/roller_node.c, modules/ (protokół, kryptografia, radio, przyciski)
gateway/         bramka (Python): proto/, service/, radio/, measurements/ (etap 3), tests/
central/         centrala: compose.yaml, broker/, backend/, frontend/
tools/           klucze czujników, certyfikaty, konta panelu, wdrożenie bramki, pomiary
measurements/    wyniki pomiarów łącza (etap 3)
secrets/         klucze i certyfikaty (poza repozytorium)
docs/            dokumentacja
```

Python generuje wektory testowe do `common/rg_test_vectors.h`, a firmware sprawdza je przy starcie. Zgodność C i Pythona jest więc sprawdzona, zanim cokolwiek trafi w eter.

## 6. Kierunki rozwoju

- druga bramka (zakłócacz musiałby pokryć oba odbiorniki),
- RDP poziom 1 i klucze owinięte kluczem sprzętowym (SAES/DHUK),
- wymiana kluczy przez ECDH X25519 (klucz prywatny nie opuszcza MCU),
- bramka bez kluczy czujników (jak w LoRaWAN),
- centrala w usługach zarządzanych GCP (Cloud Run, Cloud SQL),
- dokładniejsza analiza wzorców impulsów w centrali.
