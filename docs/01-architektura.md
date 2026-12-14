# Roller Guard: architektura systemu

> Status: **propozycja do akceptacji**, 13.12.2026.
> Dokument opisuje decyzje projektowe wraz z uzasadnieniem. Szczegółowa specyfikacja protokołu (etap 5) i model zagrożeń trafią do osobnych plików na bazie rozdziałów 4 i 5.

## 1. Problem i wymagania

Temat 3: **linkowy czujnik otwarcia rolet**. Rozwijanie linki generuje ciąg impulsów. Klasyczne urządzenie analizuje je lokalnie: pojedynczy impuls ignoruje, a na 3 szybkie impulsy podnosi alarm. Nasze ulepszenie polega na tym, że informacja o impulsach trafia do centrali i tam jest analizowana.

| ID | Wymaganie | Źródło |
|----|-----------|--------|
| W1 | Wiele czujników, system skalowalny | temat |
| W2 | Przesyłanie impulsów do centrali, analiza w centrali | temat |
| W3 | Ochrona przed nieautoryzowanym dostępem i sabotażem, zwłaszcza w części radiowej | temat |
| W4 | Uwierzytelnienie, integralność i poufność w kanałach czujnik–bramka oraz bramka–centrala | etap 4 |
| W5 | Plan dystrybucji i przechowywania kluczy | etap 4 |
| W6 | Co najmniej 2 mechanizmy bezpieczeństwa wbudowane w MCU | etap 4 |
| W7 | Własny protokół radiowy: architektura, budowa ramki, diagramy sekwencji | etap 5 |
| W8 | Pisemna instrukcja uruchomienia HW+SW dla innego zespołu | etap 6b |
| W9 | Podpasmo 868,0–868,6 MHz: 25 mW ERP, cykl pracy ≤ 1 % | ETSI EN 300 220 |
| W10 | Centrala uruchamiana lokalnie, z możliwością przeniesienia do Google Cloud (GCP) | zespół |

Nasz nadrzędny cel jakościowy: łącze radiowe odporne na podsłuch, podszywanie się i powtórzenie, a w granicach fizyki także na zagłuszanie. **Zagłuszenia nie da się zablokować, ale nie może ono przejść niezauważone.**

## 2. Architektura

```mermaid
flowchart LR
    N1["Czujnik<br/>Nucleo-U545RE + shield PW<br/>firmware C"]
    NX["kolejne czujniki"]
    GW["Bramka<br/>RPi czarne + RFM95<br/>Python"]
    subgraph CENTRAL["Centrala: laptop, docelowo GCP · Docker Compose"]
        BR["Broker MQTT<br/>Mosquitto, mTLS"]
        BE["Backend<br/>FastAPI: analiza, alarmy, API"]
        DB[("Baza<br/>SQLite → Cloud SQL")]
        FE["Frontend<br/>panel operatora<br/>Caddy: HTTPS"]
    end
    OP(["Operator<br/>przeglądarka"])
    N1 <-->|"868,1–868,5 MHz FSK, skakanie co 1 s<br/>AES-128-CCM"| GW
    NX -.-> GW
    GW <-->|"MQTT, TLS 1.3, certyfikaty obu stron<br/>tylko połączenie wychodzące z bramki"| BR
    BR <--> BE
    BE --- DB
    FE <-->|"REST + WebSocket"| BE
    OP <-->|"HTTPS + logowanie"| FE
```

| Węzeł | Sprzęt | Odpowiedzialność |
|-------|--------|------------------|
| **Czujnik** | Nucleo-U545RE + shield PW (RFM95, przyciski B1–B3, LED1–5, LCD) | B1: impuls z linki, B2: tamper (otwarcie obudowy). Lokalna logika „3 impulsy w 2 s”, bufor zdarzeń, szyfrowanie, odpowiedzi na odpytywanie, wykrywanie zagłuszenia po swojej stronie, status na LCD/LED |
| **Bramka** | RPi czarne + RFM95 | Koordynator sieci radiowej: rejestr węzłów i kluczy, sesje, potwierdzenia, cykliczne odpytywanie (nadzór), monitor zakłóceń RF, most radio ↔ MQTT. Alarmy łącza (zagłuszanie, utrata nadzoru) podnosi sama, bo tylko ona widzi radio. Impulsów nie interpretuje |
| **Centrala** | laptop, docelowo GCP | „Maszyna o dużej mocy obliczeniowej” z tematu: broker MQTT, backend (analiza impulsów, alarmy, historia, API), frontend (panel operatora, komendy do czujników) |

Złote RPi jest na razie poza zakresem. Może wrócić jako drugi czujnik albo przekaźnik (rozdz. 7).

## 3. Decyzje projektowe

### D1. Gwiazda z odpytywaniem zamiast mesh

Pierwotny pomysł zakładał sieć mesh dla odporności na zagłuszanie. Po analizie mesh odpada:

- **Zagłuszanie działa na odbiornik.** Zakłócacz przy bramce oślepia ją bez względu na to, którędy idzie ramka, bo przekaźnik także nadaje do bramki. Mesh pomaga na słaby sygnał (zasięg, przeszkody), a nie na zakłócacz.
- **Mesh poszerza powierzchnię ataku.** Przekaźnik może selektywnie gubić ramki (*selective forwarding*, *blackhole*). Dochodzą ataki na routing (*sinkhole*, *wormhole*), konieczność deduplikacji i TTL, a zajętość kanału rośnie co najmniej dwukrotnie przy limicie 1 %.
- **Zasięg.** Jeśli pomiary z etapu 3 (LOS/NLOS) pokazują, że jedna bramka pokrywa chroniony obszar, przekaźnik nie jest potrzebny.
- **Skuteczna obrona przed zagłuszaniem w tej klasie systemów** (por. EN 50131-5-3 dla bezprzewodowych systemów alarmowych) to nadzór łącza i wykrywanie zakłóceń. System nie zapobiega zagłuszeniu, ale gwarantuje, że nie da się go wyłączyć po cichu (D5).

**Decyzja:** topologia gwiazdy. Bramka cyklicznie odpytuje każdy węzeł w trybie wyzwanie–odpowiedź. Ramka od początku ma pole TTL, dlatego prosty przekaźnik jednoskokowy da się dodać później bez zmiany formatu. Szyfrowanie jest end-to-end, więc przekaźnik nie zna treści ani nie może jej zmienić. Wariantem rozwojowym o realnej wartości przeciw zagłuszaniu jest **druga bramka** (odbiór z dwóch miejsc): zakłócacz musiałby wtedy pokryć oba odbiorniki.

### D2. Warstwa fizyczna: FSK 50 kb/s, 5 kanałów 868,1–868,5 MHz

- Działa już na obu końcach i była mierzona w etapie 3.
- Krótki czas nadawania (ok. 9 ms na ramkę, [02-protokol.md](02-protokol.md) rozdz. 11) pozwala przy limicie 1 % odpytywać często, a od tego zależy czas wykrycia sabotażu, czyli parametr bezpieczeństwa.
- Alternatywą byłaby **LoRa**: sprzętowa korekcja błędów i zysk przetwarzania, ale około 10× dłuższy czas nadawania (ok. 100 ms) i nowy tryb w sterowniku bramki.
- Parametry PHY są wyłącznie w [common/radio_params.h](../common/radio_params.h), więc zmiana modulacji nie dotyka protokołu.
- Słowo synchronizacji zmieniamy z domyślnego bibliotecznego na własne. To nie jest zabezpieczenie, tylko tani filtr ramek innych zespołów nadających w tym samym laboratorium.
- **Dynamiczna zmiana modulacji: odrzucona.** Atakujący z SDR rozpozna modulację i przepływność w kilka sekund, więc nie jest to tajemnica (zasada Kerckhoffsa). Zmiana komplikowałaby za to synchronizację i testy. Odporność daje skakanie po kanałach (D5), a poufność kryptografia (D3).

### D3. Kryptografia radia: AES-128-CCM, klucz per węzeł, klucz sesyjny

- **AEAD**: szyfrowanie i uwierzytelnienie w jednym przebiegu, jednym kluczem. CCM to standard w IEEE 802.15.4, Zigbee i BLE.
- **CCM zamiast GCM**: przy krótkim znaczniku GCM traci bezpieczeństwo (NIST SP 800-38D dopuszcza 64-bitowe znaczniki tylko z dodatkowymi ograniczeniami), CCM nie ma tej słabości.
- **Znacznik 8 B**: szansa podrobienia ramki wynosi 2⁻⁶⁴ na próbę, a przy limicie 1 % atakujący wykona ok. 4000 prób na godzinę. Znacznik 16 B to 8 B więcej na każdej ramce bez praktycznego zysku.
- **Klucz długoterminowy `K_node`**: losowy, osobny dla każdego węzła. Przejęcie jednego czujnika nie kompromituje pozostałych.
- **Klucz sesyjny `K_s`** jest ustalany przy każdym starcie węzła (JOIN) z dwóch losowych nonce'ów, z TRNG węzła i bramki. KDF to HMAC-SHA256. Zyskujemy na tym, że:
  - liczniki ramek startują od zera bez zapisu do Flash (brak zużycia pamięci),
  - nagrania sprzed restartu przestają działać (inny klucz),
  - uwierzytelnienie jest wzajemne: węzeł sprawdza, że rozmawia z prawdziwą bramką.
- **Nagłówek jest jawny, ale uwierzytelniony** (AAD). Typ wiadomości i treść są zaszyfrowane, a wszystkie ramki mają stałą długość. Podsłuchujący nie odróżni alarmu od odpowiedzi na odpytanie, a zakłócacz reaktywny nie może zagłuszać „tylko alarmów”.
- **Sprzętowe CRC-16 zostaje**, ale wyłącznie do odsiewania przekłamań. CRC nie jest zabezpieczeniem, bo każdy może je przeliczyć.

### D4. Ochrona przed powtórzeniem i opóźnieniem

| Mechanizm | Przed czym chroni |
|-----------|-------------------|
| 32-bitowy licznik ramek `fcnt` per kierunek, akceptowany tylko większy od ostatniego, wchodzi do nonce CCM | powtórzenie ramki w bieżącej sesji |
| Sesje z D3 | powtórzenie ramki z poprzedniej sesji (inny klucz) |
| **Znacznik czasu sesji** w każdej ramce (ms od JOIN), okno ±2 s względem śledzonego przesunięcia zegara węzła | atak „zagłusz, nagraj, odtwórz później” (klasa *RollJam*). Same liczniki są wobec niego bezradne: bramka nigdy nie widziała oryginału, więc licznik wygląda na świeży |
| Odpowiedź na odpytanie zawiera `fcnt` zapytania (wyzwanie–odpowiedź) | podstawienie starej odpowiedzi |
| Odnawianie sesji co 24 h | rotacja klucza, ograniczenie dryfu zegara |

### D5. Zagłuszanie: wykrywanie, nadzór, fail-secure

1. **Nadzór.** Bramka odpytuje każdy węzeł co `T_poll` (w demo 5 s). Trzy kolejne braki odpowiedzi kończą się alarmem „utrata nadzoru: możliwy sabotaż lub zagłuszanie”.
2. **Monitor tła RF w bramce.** W spoczynku bramka próbkuje RSSI. Poziom wyższy od wyuczonego tła o 20 dB przez ponad 1 s, bez poprawnych ramek, daje alarm „zagłuszanie”.
3. **Węzeł.** Brak potwierdzenia po N próbach przy wysokim RSSI oznacza lokalny stan „zagłuszanie” (LED/LCD). Zdarzenia trafiają do bufora ze znacznikami czasu i zostaną wysłane po odzyskaniu łącza. Lokalna logika „3 impulsy” działa dalej.
4. **Niepotwierdzone zdarzenie jest dołączane do każdej odpowiedzi na odpytanie.** Atakujący zagłuszający tylko spontaniczne ramki zdarzeń i tak przepuści alarm w odpowiedziach na odpytanie. Jeśli zagłuszy także je, zadziała punkt 1.
5. **Skakanie po kanałach** (zrealizowane, [02-protokol.md](02-protokol.md) rozdz. 8.5): 5 kanałów 868,1–868,5 MHz, kanał zmienia się co 1 s według sekwencji z AES i klucza sieci `K_hop`. Zagłuszacz jednokanałowy nie przerywa łącza, a bramka wykrywa go i podaje kanał w alarmie. Nie pomaga na szerokopasmowy albo reaktywny zakłócacz SDR (HackRF pokrywa całe 600 kHz podpasma). Wtedy działa punkt 1. Skakanie da się wyłączyć (`RG_HOPPING=0`), żeby porównać oba tryby w testach.

**Wynik:** czujnika nie da się wyłączyć po cichu. Każde skuteczne zagłuszenie kończy się alarmem w centrali najpóźniej po `3 × T_poll`.

### D6. Bez własnej korekcji błędów: CRC i retransmisje (ARQ)

Ramki są krótkie (44 B). Przy zagłuszaniu błędy są paczkowe i niszczą całą ramkę, czego prosta korekcja nie naprawi. Kod Hamminga (7,4) wydłużyłby ramkę o 75 % i zjadł budżet cyklu pracy. Ponowienie z losowym odstępem (TRNG) jest tańsze i skuteczniejsze.

### D7. Podpisy cyfrowe tam, gdzie mają sens

W radiu nie: podpis ECDSA P-256 ma 64 B, więcej niż cała ramka, i nie daje nic ponad AEAD z kluczem per węzeł. Niezaprzeczalność nie jest tu wymagana. Podpisy działają w kanale bramka–centrala (certyfikaty ECDSA w mTLS). Kierunek rozwoju: provisioning oparty na ECDH X25519, w którym klucz prywatny węzła jest generowany w MCU i nigdy go nie opuszcza (biblioteka ST CMOX ma gotową implementację).

### D8. Bramka kończy kryptografię radiową, do centrali MQTT przez mTLS

- Potwierdzenia wychodzą z bramki w kilkadziesiąt ms, bez wycieczki do serwera, co daje prostą i niezawodną obsługę radia.
- Kanał bramka–centrala: TLS 1.3, uwierzytelnienie obu stron certyfikatami z własnego CA (wzorem lab. MQTT), ACL w brokerze według nazwy z certyfikatu (bramka publikuje tylko w swoich tematach).
- **Bramka tylko nawiązuje połączenie, niczego nie nasłuchuje.** RPi nie musi być osiągalne z internetu, a przeniesienie centrali do chmury nie wymaga otwierania portów w sieci, w której stoi bramka.
- Kosztem jest to, że bramka przechowuje klucze węzłów: plik z prawami 0600, usługa na osobnym koncie. Kierunek rozwoju to bramka jako „głupi przekaźnik” z kluczami tylko w centrali, jak w LoRaWAN.

### D9. Mechanizmy bezpieczeństwa MCU (wymóg: co najmniej 2)

| Mechanizm STM32U545 | Użycie |
|---------------------|--------|
| **TRNG** (RNG) | nonce w JOIN, losowe odstępy retransmisji |
| **AES** (sprzętowy) | AES-128-CCM ramek |
| **HASH** (sprzętowy) | HMAC-SHA256 w KDF klucza sesyjnego |
| **UID** (96 b) | tożsamość urządzenia przy provisioningu, przesyłana zaszyfrowana w JOIN i sprawdzana przez bramkę |
| RDP poziom 1 (opcja) | blokada odczytu Flash, a więc klucza, przez SWD |

Zabezpieczenie ryzyka: jeśli sprzętowy CCM w HAL sprawi problemy ze zgodnością z Pythonem, AES-CCM przechodzi na bibliotekę ST CMOX (programowo). TRNG, HASH i UID nadal spełniają wymóg W6.

### D10. Centrala w kontenerach, przenośna do GCP

- **Wszystkie komponenty centrali** (broker, backend, frontend) **działają w kontenerach opisanych jednym plikiem Docker Compose.** Lokalnie wystarczy `docker compose up` na laptopie.
- **Przeniesienie do GCP, krok 1:** ten sam plik Compose na maszynie Compute Engine (np. e2-small) ze stałym adresem IP. Firewall przepuszcza tylko 8883 (MQTT z mTLS) i 443 (HTTPS).
- **Krok 2 (opcjonalnie):**
  - backend i frontend przechodzą do Cloud Run, baza do Cloud SQL, sekrety do Secret Manager;
  - broker zostaje na maszynie wirtualnej, bo Cloud Run przyjmuje tylko HTTP, gRPC i WebSocket, a nie surowe TCP potrzebne MQTT;
  - zarządzanego brokera MQTT w GCP nie ma od wyłączenia Cloud IoT Core w sierpniu 2023.
- **Konfiguracja wyłącznie przez zmienne środowiskowe:** adres brokera, nazwy hostów i `DATABASE_URL`. W kodzie nie ma „localhost”, a sekrety nie trafiają do obrazów ani do repozytorium.
- **Baza:** SQLite w wolumenie (jedna instancja wystarcza). Dostęp przez SQLAlchemy, więc przejście na Cloud SQL (PostgreSQL) to zmiana `DATABASE_URL`.
- **Certyfikat brokera** ma w polu SAN zarówno adres laptopa, jak i docelową nazwę w GCP. Przeniesienie centrali to dla bramki zmiana jednej linii w konfiguracji.
- **HTTPS panelu:** Caddy, lokalnie z certyfikatem z naszego CA, w GCP automatycznie z Let's Encrypt dla domeny.
- **Frontend:** React + Vite + TypeScript. Budowany do plików statycznych, więc da się go hostować gdziekolwiek. To popularny stos, który zespół przejmujący projekt łatwo przeczyta.

## 4. Protokół (skrót)

Pełna specyfikacja, w tym układ bajtów, reguły odbioru, procedury, diagramy sekwencji i format MQTT, jest w [02-protokol.md](02-protokol.md). Najważniejsze cechy:

- **Każda ramka ma 44 B:** 12 B nagłówka (jawny, uwierzytelniony poza polem `ttl`), 24 B szyfrowanego ładunku i 8 B MIC.
- **Klasy ramek:** JOIN_REQ i JOIN_ACK (ustanowienie sesji kluczem `K_node`) oraz DATA (kluczem sesyjnym `K_s`).
- **Wiadomości DATA:** EVENT (do 6 impulsów: czas pierwszego i odstępy), TAMPER, STATUS (odpowiedź na POLL), ACK, POLL, CMD. Typ wiadomości jest zaszyfrowany.
- **Ochrona przed powtórzeniem:** każda ramka niesie licznik `fcnt` i znacznik czasu sesji `t_ms`.
- **Synchronizacja stanu:** każda ramka niesie flagi stanu nadawcy (uzbrojenie, alarm lokalny, tamper, zagłuszanie, zaległe zdarzenia).
- **Czas nadawania:** ok. 8,8 ms na ramkę. Przy `T_poll` = 5 s jeden węzeł zajmuje 0,18 % cyklu pracy. Przy `T_poll` = 60 s bramka obsłuży ok. 50 węzłów na kanał.
- **Kanał bramka–centrala:** MQTT po TLS 1.3 z certyfikatami obu stron. Tematy `rg/v1/gw/{gw}/...` dla stanu bramki, zdarzeń, stanu węzłów, alarmów i komend. *Last Will* zgłasza utratę bramki.

Zgodność implementacji C i Pythona pilnują wektory testowe w [common/rg_test_vectors.h](../common/rg_test_vectors.h). Obejmują wektory z RFC 3610 (AES-CCM) i RFC 4231 (HMAC-SHA256) oraz pełny scenariusz JOIN → POLL → STATUS → EVENT → ACK.

## 5. Model zagrożeń (skrót)

**Atakujący:** zespół z SDR (HackRF, RTL-SDR) w zasięgu radia, z dostępem do sieci LAN, ewentualnie z fizycznym dostępem do czujnika.
**Priorytet:** M (must), S (should), C (could), według rozdz. 7.

| # | Zagrożenie | Przeciwdziałanie | Prio |
|---|-----------|------------------|:----:|
| Z1 | Podsłuch treści | AES-CCM | M |
| Z2 | Analiza ruchu (kto, kiedy, jaki typ) | szyfrowany typ, stała długość ramek. Ryzyko resztkowe: moment nadania zdarzenia | M |
| Z3 | Podszycie się pod czujnik | MIC z `K_s`, klucz per węzeł | M |
| Z4 | Podszycie się pod bramkę (fałszywe POLL/ACK/CMD) | wzajemne uwierzytelnienie w JOIN, MIC | M |
| Z5 | Modyfikacja ramki (bit-flip) | MIC | M |
| Z6 | Powtórzenie (replay) | `fcnt` i sesje | M |
| Z7 | Zagłuszenie, nagranie i późniejsze odtworzenie | znacznik czasu sesji, okno ±2 s | M |
| Z8 | Powtórzenie JOIN_REQ (wymuszenie resetu sesji) | stara sesja ważna do pierwszej ramki nowej, limit częstości | M |
| Z9 | Zagłuszanie ciągłe | nadzór i monitor RSSI → alarm | M |
| Z9a | Zagłuszanie wąskopasmowe (jeden kanał) | skakanie po 5 kanałach według tajnej sekwencji (`K_hop`), wykrywanie per kanał | S |
| Z9b | "Ogłuszenie" odbiornika jedną silną ramką (AGC zostawia minimalne wzmocnienie LNA) | restart odbiornika z zapisem `RegLna` po każdej ramce, strażnik przy pomiarach tła | S |
| Z10 | Zagłuszanie selektywne (tylko alarmy) | stała długość, szyfrowany typ, zdarzenia powtarzane w STATUS | M |
| Z11 | Wyczerpanie budżetu radiowego przez wymuszane retransmisje | limit prób, wykładniczy backoff, licznik cyklu pracy | S |
| Z12 | Otwarcie obudowy czujnika | tamper (B2) → zdarzenie TAMPER | M |
| Z13 | Usunięcie lub wyłączenie czujnika | nadzór (Z9) | M |
| Z14 | Wydobycie klucza z czujnika przez SWD | klucz per węzeł ogranicza skutki, RDP poziom 1 | S |
| Z15 | Klonowanie czujnika | UID w JOIN. Rozwojowo: klucz owinięty kluczem sprzętowym DHUK (SAES) | C |
| Z16 | MITM, fałszywa bramka lub fałszywy broker | mTLS z własnym CA, ACL według CN | M |
| Z17 | Utrata bramki (wyłączenie, odcięcie sieci) | *Last Will* i stan retained → alarm w centrali | M |
| Z18 | Wstrzyknięcie lub powtórzenie komendy przez broker | ACL, `cmd_id` i czas ważności komendy | S |
| Z19 | Nieuprawniony dostęp do panelu i komend | HTTPS i logowanie (hasła argon2), komendy tylko przez backend | S |
| Z20 | Przejęcie RPi lub hosta centrali przez sieć | bramka bez portów przychodzących, SSH tylko na klucze, brak domyślnych haseł, firewall (w GCP tylko 8883 i 443), usługi na osobnych kontach | S |
| Z21 | Wyciek sekretów (klucze, certyfikaty) | sekrety poza repozytorium i obrazami kontenerów, w GCP Secret Manager | M |
| Z22 | Zniekształcone ramki (fuzzing parsera) | ścisła walidacja przed odszyfrowaniem, stała długość | M |
| Z23 | Wymuszenie starszej wersji protokołu | wersja w AAD i w tematach MQTT, nieznane wersje odrzucane | M |

## 6. Struktura repozytorium (docelowa)

```text
roller-guard/
├── common/              parametry radia i protokołu wspólne dla C i Pythona, wektory testowe kryptografii
├── node/firmware/       czujnik (Nucleo): apps/roller_node.c + modules/{proto,crypto,sensor,ui}
├── gateway/             bramka (RPi czarne), Python
│   ├── radio/             sterownik SX1276
│   ├── proto/             ramki, kryptografia, sesje
│   ├── service/           usługa bramki: odpytywanie, nadzór, monitor RSSI, most MQTT
│   ├── measurements/      kod pomiarowy z etapu 3
│   └── tests/
├── central/             centrala: laptop teraz, GCP później
│   ├── compose.yaml       ten sam plik lokalnie i na maszynie w GCP
│   ├── .env.example       konfiguracja: nazwy hostów, adresy, ścieżki do sekretów
│   ├── broker/            Mosquitto: konfiguracja i ACL
│   ├── backend/           Python, FastAPI: subskrypcja MQTT, analiza, alarmy, baza, REST + WebSocket, logowanie
│   └── frontend/          panel operatora (React + Vite + TypeScript), serwowany przez Caddy
├── tools/               provisioning kluczy węzłów, generowanie CA i certyfikatów
├── secrets/             (w .gitignore) klucze i certyfikaty
└── docs/                architektura, protokół, model zagrożeń, sprzęt, instrukcja uruchomienia, testy
```

**Wspólne wektory testowe:** Python generuje je do `common/`, a firmware sprawdza przy starcie (samotest kryptografii). Zgodność C ↔ Python jest więc potwierdzona, zanim cokolwiek trafi w eter.

## 7. Zakres i harmonogram

**Must**, czyli minimum na demonstrację:
- ramka v1, AES-CCM, JOIN z sesją, `fcnt`, znacznik czasu, w C i w Pythonie
- EVENT z ACK i retransmisjami, TAMPER
- POLL/STATUS, nadzór, alarm utraty nadzoru
- monitor RSSI w bramce
- centrala w Docker Compose: broker z mTLS i ACL, backend (analiza, alarmy, historia), panel z logowaniem
- provisioning kluczy, generowanie certyfikatów, samotest kryptografii
- dokumentacja: architektura, protokół, model zagrożeń, instrukcja uruchomienia

**Should:**
- wykrywanie zagłuszenia po stronie węzła, bufor zdarzeń, LCD
- komendy z panelu (uzbrój/rozbrój, identyfikuj, nowa sesja)
- RDP poziom 1, utwardzenie RPi

**Could:**
- wdrożenie centrali na maszynie Compute Engine w GCP
- złote RPi jako drugi czujnik albo przekaźnik jednoskokowy
- ~~kanał zapasowy~~ → zrealizowane szerzej jako skakanie po 5 kanałach ([02-protokol.md](02-protokol.md) rozdz. 8.5)
- provisioning przez ECDH X25519 (CMOX)
- analiza wzorców impulsów w centrali („AI”)

**Świadomie poza zakresem** (opisane jako kierunki rozwoju): pełny mesh z routingiem, secure boot, TPM, druga bramka, centrala w usługach zarządzanych GCP (Cloud Run, Cloud SQL).

| Dzień | Cel | Kryterium „gotowe” |
|-------|-----|--------------------|
| Nd 13.12 | akceptacja architektury, specyfikacja ramki, biblioteka `proto` w Pythonie z testami i wektorami, szkielet `central/` (Compose, broker z mTLS, skrypt CA) | testy przechodzą, testowy klient łączy się z brokerem po mTLS |
| Pn 14.12 | firmware Nucleo: RNG/AES/HASH, JOIN, EVENT/ACK, POLL/STATUS, przyciski/LED. Bramka: sesje, ACK, nadzór, publikacja MQTT | JOIN i zdarzenie z ACK między Nucleo a bramką w eterze, zdarzenie widoczne w brokerze |
| Wt 15.12 | backend (analiza, alarmy, API), frontend (panel), monitor RSSI, dokumentacja | całość: impulsy → alarm w panelu; wyłączenie Nucleo → alarm nadzoru |
| Śr 16.12 | próba generalna, poprawki, punkty „Could” | instrukcja uruchomienia sprawdzona od zera |

### Ryzyka

| Ryzyko | Plan awaryjny |
|--------|---------------|
| Na demonstracji jest tylko jeden czujnik, a temat wymaga wielu | skalowalność wynika z projektu (adresacja, klucze per węzeł, budżet radiowy w [02-protokol.md](02-protokol.md) rozdz. 11). Złote RPi wraca jako drugi czujnik, jeśli zostanie czas |
| Sprzętowy CCM w HAL niezgodny z Pythonem | AES-CCM z biblioteki CMOX |
| Czas (jedna osoba) | twarda kolejność Must → Should → Could |
| Opóźnienia Pythona na bramce przy ACK | odpytywanie SPI w ciasnej pętli, limit ACK 200 ms po stronie węzła |
| Koszty i konfiguracja GCP | wdrożenie tylko jako Could. Przenośność gwarantuje sam projekt kontenerowy (D10) |
