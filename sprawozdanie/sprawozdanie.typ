#import "template.typ": *

#show: project.with(
  title: "Bezpieczeństwo internetu rzeczy",
  subtitle: "Projekt: Linkowy czujnik otwarcia rolet",
  authors: (
    "Wiktor Zawadzki", ""
  ),
  date: "27.11.2026",
)

// Pliki obok tego dokumentu: template.typ, bib.bib, schematy/*.svg (eksport z draw.io).

#set text(lang: "pl")
#set heading(numbering: "1.1")   // usuń, jeśli szablon sam numeruje nagłówki
#set math.equation(numbering: "(1)")

// ── Styl tabel ────────────────────────────────────────
// Wspólny wygląd tabel sprawozdania, w kolorze przewodnim projektu (#6B6C34),
// tym samym co na schematach i w panelu operatora.

// Kolory motywu: zmiana tutaj zmienia wszystkie tabele
#let rg-oliwka = rgb("#6B6C34") // nagłówek tabeli, linia zamykająca, numer w podpisie
#let rg-tlo = rgb("#F6F6F0") // tło co drugiego wiersza
#let rg-separator = [. ] // „Tabela 3.2. Opis”; zmień na [: ], jeśli szablon PW wymaga dwukropka

// Nagłówek na oliwkowym tle (powtarzany na kolejnych stronach), wiersze na przemian
// białe i jasnooliwkowe, bez linii pionowych, tabelę zamyka linia w kolorze motywu.
#let tabela(kolumny, wyrownanie, naglowek, ..komorki) = {
  set text(size: 0.92em, number-width: "tabular")
  table(
    columns: kolumny,
    align: wyrownanie,
    stroke: none,
    inset: (x: 6pt, y: 5pt),
    fill: (x, y) => if y == 0 { rg-oliwka } else if calc.even(y) { rg-tlo },
    table.header(..naglowek.map(c => text(fill: white, weight: "bold", c))),
    ..komorki,
    table.hline(stroke: 1pt + rg-oliwka),
  )
}

// Puste komórki do wypełnienia wynikami: puste(liczba_kolumn, liczba_wierszy).
#let puste(kolumny, wiersze) = range(kolumny * wiersze).map(_ => [])

// Podpis nad tabelą (konwencja polska), „Tabela 3.2.” pogrubione w kolorze motywu;
// długie tabele mogą przechodzić na następną stronę.
#let styl-tabel(dok) = {
  show figure.where(kind: table): set figure.caption(position: top)
  show figure.where(kind: table): set block(breakable: true)
  show figure.where(kind: table): it => {
    show figure.caption: c => {
      if c.numbering != none {
        text(fill: rg-oliwka, weight: "bold")[#c.supplement #context c.counter.display(c.numbering)#rg-separator]
      }
      c.body
    }
    it
  }
  dok
}

#show: styl-tabel

// ── Rysunki: podpis pod rysunkiem, „Rysunek 3.” w kolorze motywu ────────────────────────────
#let rys(plik, podpis, szer: 100%) = figure(
  image("schematy/" + plik + ".svg", width: szer),
  caption: podpis,
)

#show figure.where(kind: image): it => {
  show figure.caption: c => {
    text(fill: rg-oliwka, weight: "bold")[#c.supplement #context c.counter.display(c.numbering)#rg-separator]
    c.body
  }
  it
}

// Miejsca do uzupełnienia wynikami (czerwone w PDF; wyszukaj „uzupelnij” przed oddaniem)
#let uzupelnij(opis) = text(fill: rgb("#B3361F"), weight: "bold")[[UZUPEŁNIJ: #opis]]

= Wstęp

== Cel projektu
Celem projektu jest prototyp systemu wykrywania włamań przez okna z roletami (_Roller Guard_). Linkowy czujnik otwarcia rolety przesyła drogą radiową każdy impuls z linki przez bramkę do centrali. Centrala analizuje impulsy, podnosi alarmy i udostępnia panel operatora do zdalnego zarządzania czujnikami. System zostanie przekazany innemu zespołowi do testów z użyciem SDR, dlatego priorytetem jest bezpieczeństwo łącza radiowego.

== Założenia projektowe
- zarządzanie z panelu operatora w centrali, uruchamianej lokalnie albo w Google Cloud;
- łączność w podpaśmie 868,0–868,6 MHz (≤ 25 mW ERP, cykl pracy ≤ 1 % @etsi300220);
- skalowalność i ochrona przed nieautoryzowanym dostępem i sabotażem, zwłaszcza w części radiowej;
- analiza impulsów w centrali, prosta logika lokalna w czujniku;
- jawny projekt, bezpieczeństwo oparte wyłącznie na kluczach (zasada Kerckhoffsa @kerckhoffs).

== Struktura sprawozdania
Rozdziały 2–9 odpowiadają etapom 1–6b. Protokół (etap 5, rozdział @sec:protokol[]) opisano przed bezpieczeństwem (etap 4, rozdział @sec:bezpieczenstwo[]), bo zabezpieczenia odwołują się do pól ramki.

#pagebreak()

= Rozpoznanie tematu <sec:rozpoznanie>

== Opis problemu <sec:opis>
Czujnik linkowy w skrzynce rolety generuje impulsy proporcjonalne do przesunięcia pancerza. Typowe urządzenie ocenia je lokalnie (np. 3 impulsy w 2 s oznaczają alarm). Takie rozwiązanie ma trzy słabości:
- regułę da się obejść, podnosząc roletę powoli;
- nie ma historii zdarzeń;
- łącze bez kryptografii można podsłuchać, podrobić, powtórzyć albo zagłuszyć.

W projekcie każdy impuls trafia ze znacznikiem czasu do centrali. Centrala stosuje regułę szybkiego ruchu (≥ 3 impulsy w 2 s) i wolnego ruchu (≥ 6 w 60 s). Atakujący ma SDR w zasięgu radia i dostęp do sieci LAN, ale nie zna kluczy; dostęp fizyczny do czujnika jest osobną kategorią zagrożeń (@sec:zagrozenia[rozdz.]).

== Role węzłów
Czujnik jest węzłem końcowym. Bramka jest koordynatorem sieci radiowej: jako jedyna widzi eter, więc zarządza sesjami, nadzoruje łącza i wykrywa zagłuszanie. Centrala jest węzłem obliczeniowym. Przekaźnik przewidziano w formacie ramki (pole `ttl`), ale go nie zaimplementowano.

== Architektura sieci <sec:architektura>
System składa się z segmentów radiowego, sieciowego (MQTT po TLS) i użytkownika (HTTPS), z których każdy ma osobne zabezpieczenia (@rys:architektura[rys.]).

#rys("2.3-architektura-systemu", [Architektura systemu], szer: 85%) <rys:architektura>

Wybrano gwiazdę z cyklicznym odpytywaniem czujników przez bramkę; brak odpowiedzi jest sygnałem sabotażu. Sieć mesh odrzucono z trzech powodów:
- nie chroni przed zakłócaczem przy bramce, bo przekaźnik też nadaje do bramki;
- poszerza powierzchnię ataku (_selective forwarding_, _sinkhole_);
- podwaja zajętość kanału.

Obroną przed zagłuszaniem jest nadzór łącza (por. EN 50131-5-3 @en50131).

== Typy węzłów i ich zadania
Zadania węzłów zestawiono w tabeli @tab:wezly[]. Bramka kończy kryptografię radiową. Dzięki temu potwierdzenia nie czekają na serwer, a bramka nie nasłuchuje na żadnym porcie. Kosztem jest przechowywanie kluczy czujników w bramce.

#figure(
  tabela(
    (auto, auto, 1fr),
    (left, left, left),
    ([Węzeł], [Sprzęt], [Zadania]),
    [czujnik], [NUCLEO-U545RE + RFM95W], [impulsy linki i styk obudowy; lokalna reguła alarmowa; bufor zdarzeń; szyfrowanie; odpowiedzi na odpytanie; wykrywanie zagłuszania],
    [bramka], [Raspberry Pi + RFM95W], [rejestr kluczy; sesje, potwierdzenia, odpytywanie i nadzór; skakanie po kanałach; monitor tła RF; most radio ↔ MQTT],
    [centrala], [Docker Compose], [broker MQTT; analiza impulsów, alarmy, historia; panel operatora],
  ),
  caption: [Typy węzłów i ich zadania],
) <tab:wezly>

== Potrzeby transmisyjne
Ruch radiowy tworzą cykliczne odpytywanie (POLL co $T_"poll"$ = 5 s, odpowiedź STATUS) oraz zdarzenia EVENT i TAMPER potwierdzane przez bramkę (@tab:potrzeby[tab.]). Wszystkie ramki radiowe mają 44 B i zaszyfrowany typ. Połączenie z brokerem zawsze nawiązuje bramka i w nim subskrybuje komendy.

#figure(
  tabela(
    (auto, auto, 1fr, auto),
    (left, left, left, left),
    ([Komunikat], [Kierunek], [Kiedy], [Potwierdzenie]),
    [JOIN_REQ, JOIN_ACK], [czujnik ⇄ bramka], [start, utrata sesji, REKEY, sesja > 24 h], [JOIN_ACK],
    [POLL, STATUS], [bramka ⇄ czujnik], [co 5 s], [STATUS],
    [EVENT, TAMPER], [czujnik → bramka], [ruch linki, zmiana stanu obudowy], [ACK, do 3 ponowień],
    [CMD], [bramka → czujnik], [polecenie operatora], [ACK],
    [zdarzenia, stany, alarmy], [bramka → centrala], [po zmianie; stan bramki co 30 s], [MQTT QoS 1],
    [komenda, wynik], [centrala ⇄ bramka], [na żądanie operatora], [MQTT QoS 1],
    [panel], [przeglądarka ⇄ centrala], [REST, zmiany przez WebSocket], [HTTPS],
  ),
  caption: [Potrzeby transmisyjne],
) <tab:potrzeby>

== Wykonalność prototypu
Prototyp zbudowano ze sprzętu laboratoryjnego (@tab:moduly[tab.]). Linkę rolety symulują przyciski, a skalowalność wynika z adresacji, kluczy osobnych dla czujników i budżetu radiowego. Kluczowe ograniczenia spełniono z zapasem:
- cykl pracy: ramka trwa 8,8 ms (@eq:toa[wzór]), więc odpytywanie co 5 s zajmuje 0,18 % czasu;
- czas kryptografii: zamknięcie ramki AES-CCM trwa 5,4 ms przy 4 MHz.

== Wykorzystanie chmury
Centrala to kontenery Docker Compose konfigurowane zmiennymi środowiskowymi, z sekretami poza obrazami. W GCP plik ten można uruchomić na Compute Engine z zaporą przepuszczającą porty 8883 i 443. Broker musi zostać na maszynie wirtualnej, bo Cloud Run nie przyjmuje surowego TCP, a usługę Cloud IoT Core wyłączono w 2023 r. Backend i panel mogą przejść do Cloud Run, baza do Cloud SQL, a sekrety do Secret Manager. Bramka łączy się wychodząco, więc migracja zmienia tylko `RG_MQTT_HOST` i SAN certyfikatu brokera. Wdrożenie w GCP przygotowano, ale go nie wykonano.

#pagebreak()

= Projekt części sprzętowej <sec:sprzet>

== Wykorzystane moduły
Wykorzystane moduły zestawiono w tabeli @tab:moduly[]. Oba końce łącza używają RFM95W (SX1276 @sx1276) w trybie FSK, a parametry radia są w jednym pliku `common/radio_params.h`. STM32U545 @rm0456 wybrano ze względu na sprzętowe bloki bezpieczeństwa (@sec:mcu[rozdz.]).

#figure(
  tabela(
    (auto, 1fr, 1fr),
    (left, left, left),
    ([Węzeł], [Sprzęt], [Uwagi]),
    [czujnik], [NUCLEO-U545RE (STM32U545RET6), nakładka PW: RFM95W, B1–B3, LED1–LED5], [AES, HASH, TRNG, UID; zegar MSI 4 MHz bez kwarcu; SWD i konsola przez ST-Link],
    [bramka], [Raspberry Pi (Debian 13), RFM95W na SPI0], [Python 3.13, usługa systemd],
    [centrala], [laptop z Docker Compose], [Mosquitto (8883), FastAPI, Caddy (443)],
  ),
  caption: [Wykorzystane moduły],
) <tab:moduly>

== Schemat połączeń
Połączenia przedstawiają rysunki @rys:polaczenia-czujnika[] i @rys:polaczenia-bramki[]. W czujniku piny przełącznika anteny są wspólne z LED4 i LED5, więc te diody nie są używane. Linie EXTI przycisków kolidują z liniami DIO radia, więc przyciski są odpytywane co 5 ms. Bramka czyta stan radia z rejestrów przez SPI i nie potrzebuje linii DIO ani RESET.

#rys("3.2-polaczenia-czujnika", [Połączenia czujnika], szer: 85%) <rys:polaczenia-czujnika>

#rys("3.2-polaczenia-bramki", [Połączenia bramki], szer: 70%) <rys:polaczenia-bramki>

== Czujnik linkowy i wykrywanie sabotażu
Linkę symulują przyciski z filtrem drgań 20 ms. B1 to impuls z bębna linki, B2 przełącza styk sabotażowy obudowy, a B3 wypisuje stan czujnika na konsolę. Zdarzenie EVENT zamyka 300 ms ciszy albo 6 impulsów. Gdy czujnik jest uzbrojony, 3 impulsy w 2 s zatrzaskują alarm lokalny (LED3 miga), a jego flaga trafia do bramki w każdej ramce. LED1 pokazuje stan łącza, a LED2 nadawanie.

== Biblioteki i oprogramowanie własne
Czujnik używa bibliotek STM32U5 HAL i rfm95 z przedmiotu (na bazie LoRaMac-node). AES-CCM i HMAC zbudowano na sprzętowych AES i HASH. W bramce napisano własny sterownik SX1276 (`radio/sx1276.py`), bo protokół wymaga pełnej kontroli rejestrów (@sec:zagluszanie[rozdz.]). Pozostałe biblioteki bramki to spidev, cryptography i paho-mqtt. Centrala używa FastAPI, SQLAlchemy, argon2-cffi, React (Vite, Tailwind CSS), Mosquitto 2.0 i Caddy.

== Uruchomienie modułów
Moduły uruchamiano stopniowo (@tab:uruchomienie[tab.]). Przy uruchamianiu biblioteki rfm95 wystąpił HardFault: przerwanie DIO przerywało obsługę zegara RTC w trakcie modyfikacji listy timerów. Usunęło go wyrównanie priorytetów obu przerwań.

#figure(
  tabela(
    (auto, 1fr, 1fr),
    (left, left, left),
    ([Program], [Co sprawdza], [Wynik]),
    [`lab_blink`], [zegar, GPIO, diody], […],
    [`lab_radio_tx`], [nadawanie FSK co 1 s], […],
    [`lab_selftest`], [AES, HASH, RNG, UID, czasy], [25/25; AES-CCM 5,4 ms / 5,7 ms],
    [`rx_probe.py`], [odbiór ramek przez bramkę], […],
    [`roller_node` + bramka], [cały system], [rozdział @sec:testy[]],
  ),
  caption: [Programy uruchomieniowe],
) <tab:uruchomienie>

== Demonstracja łączności radiowej <sec:demo-radio>
Czujnik z `lab_radio_tx` nadawał ramki `HELLO-ROLLER` na 868,3 MHz, a bramka odbierała je skryptem `rx_probe.py` (treść, RSSI). Pełny protokół potwierdza test długotrwały: 471 odpytań bez straty ramki (@sec:test-dlugi[rozdz.]).

#uzupelnij[log odbioru `HELLO-ROLLER`; wyniki w tabeli @tab:uruchomienie[]]

#pagebreak()

= Badanie łącza radiowego <sec:lacze>

== Stanowisko i metodyka pomiarów
Zbadano propagację LOS i NLOS (zadania 1, 2) oraz zakłócenia z kanałów sąsiednich przy nadajniku blisko i daleko od odbiornika (zadania 3, 4). Stanowisko pokazuje rysunek @rys:stanowisko[], a jego parametry tabela @tab:konfiguracja-pomiarow[].

#rys("4.1-stanowisko-los-nlos", [Stanowisko pomiarowe LOS i NLOS], szer: 80%) <rys:stanowisko>

#figure(
  tabela(
    (auto, 1fr),
    (left, left),
    ([Parametr], [Wartość]),
    [radio], [868,3 MHz; FSK 50 kb/s, dewiacja 25 kHz, pasmo 50 kHz; 14 dBm],
    [ramka, seria], [16 B z numerem serii i ramki, CRC-16, co 500 ms; 100 ramek na punkt (zad. 1–2), 50 (zad. 3–4)],
    [odbiornik], [Raspberry Pi + RFM95W, `gateway/measurements/rx.py`],
    [nadajnik], [zad. 1–2: NUCLEO-U545RE + RFM95W (`lab_meas`); zad. 3–4: RPi 4 + Grove LoRa Radio 868 MHz (RFM95 za mostkiem UART)],
    [zakłócacz], [NUCLEO (`lab_meas`): ramki 60 B jedna za drugą (ok. 90 % czasu) na kanale ±1 (±100 kHz) i ±2 (±200 kHz)],
    [kontrola widma], [HackRF One z anteną MikroTik, tylko odbiór],
    [anteny, miejsce], […],
  ),
  caption: [Konfiguracja stanowiska pomiarowego],
) <tab:konfiguracja-pomiarow>

Ramki z błędem CRC liczono jako stracone, a średnie RSSI w skali liniowej (mW). Wykorzystano model potęgowy @rappaport z parametrami $P_r (d_0)$ i $n$ wyznaczonymi metodą najmniejszych kwadratów. Odległość $d_max$ wyznaczono dla progu $P_min$, czyli najmniejszego RSSI, przy którym PER ≤ 10 %:

$ "PER" = (N_"nadane" - N_"odebrane") / N_"nadane" , quad P_r (d) = P_r (d_0) - 10 n log_10 (d / d_0) + X_sigma $ <eq:model>

$ d_max = d_0 dot 10^((P_r (d_0) - P_min) / (10 n)) $ <eq:dmax>

== Propagacja w warunkach LOS
#figure(
  tabela(
    (auto, auto, auto, auto, auto, auto),
    (right, right, right, right, right, right),
    ([$d$ [m]], [Nadane], [Odebrane], [Błędy CRC], [PER [%]], [RSSI śr. [dBm]]),
    [1], [100], [100], [0], [0], [−9,9],
    [2], [100], [100], [0], [0], [−18,0],
    [4], [100], [100], [0], [0], [−26,3],
    [8], [100], [100], [0], [0], [−23,1],
    [11], [100], [100], [0], [0], [−30,3],
    [16], [100], [100], [0], [0], [−51,2],
  ),
  caption: [Wyniki pomiarów w warunkach LOS (wybrane punkty z 10; na całej trasie PER = 0)],
) <tab:los>

#figure(
  tabela(
    (auto, auto, auto, auto, auto, auto),
    (left, right, right, right, right, right),
    ([Scenariusz], [$d_0$ [m]], [$P_r (d_0)$ [dBm]], [$n$], [$sigma$ [dB]], [$d_max$ [m]]),
    [LOS], [1], [−6,9], [2,69], [6,1], [≈185],
    [NLOS], [1], [−10,1], [3,04], [5,7], [≈80],
  ),
  caption: [Parametry modelu potęgowego ($P_min$ = −67,9 dBm)],
) <tab:model>

Pomiary wykonano w korytarzu biurowym (16 m) i na trasie przez ściany i stropy. Na @rys:rssi[rys.] RSSI maleje liniowo z $log_10 d$, zgodnie z modelem potęgowym. Wykładnik LOS $n$ = 2,69 jest bliski wartości dla wolnej przestrzeni ($n$ = 2) i mieści się w typowym zakresie 2–3 @rappaport. Duży rozrzut ($sigma$ = 6,1 dB) wynika z odbić od ścian, podłogi i sufitu korytarza, które w jednych miejscach wzmacniają sygnał, a w innych go osłabiają. Z @eq:dmax[wzoru] dla $P_min$ = −67,9 dBm wychodzi $d_max$ ≈ 185 m, ale to tylko wynik z modelu, daleko poza zmierzonymi 16 m (na całej trasie odbiór był bezbłędny); w praktyce zasięg LOS ograniczają ściany budynku.

#figure(image("wyniki/rssi-odleglosc.svg", width: 95%), caption: [RSSI w funkcji odległości dla LOS i NLOS z prostymi modelu]) <rys:rssi>

== Propagacja w warunkach NLOS
#figure(
  tabela(
    (auto, 1fr, auto, auto, auto, auto, auto),
    (right, left, right, right, right, right, right),
    ([$d$ [m]], [Przeszkoda], [Nadane], [Odebrane], [Błędy CRC], [PER [%]], [RSSI śr. [dBm]]),
    [2], [drzwi drewniane], [100], [100], [0], [0], [−22,4],
    [8], [ściana żelbetowa], [100], [100], [0], [0], [−32,7],
    [16], [2 ściany żelbetowe, ściana szklana], [100], [100], [0], [0], [−52,1],
    [38], [2 ściany żelbetowe, 3 ściany gipsowo-kartonowe], [100], [99], [0], [1], [−67,9],
    [45], [2 ściany żelbetowe, 2 ściany gipsowo-kartonowe], [100], [100], [0], [0], [−54,1],
    [60], [strop, ściany żelbetowe], [100], [0], [–], [100], [–],
  ),
  caption: [Wyniki pomiarów NLOS (wybrane z 17 punktów)],
) <tab:nlos>

Wykładnik NLOS rośnie do $n$ = 3,04, a sygnał na tej samej odległości jest słabszy niż w LOS (na 11 m o ok. 14 dB), co odpowiada tłumieniu ścian. Próg czułości $P_min$ = −67,9 dBm wyznaczono z najsłabszego poprawnie odebranego punktu (38 m, PER 1 %). Poprawny odbiór sięgał 45 m, a na 60 i 80 m (dodatkowo przez strop) nie dotarła żadna ramka, więc rzeczywista granica leży między 45 a 60 m. Skoki RSSI wynikają głównie z liczby przeszkód: na 45 m sygnał był silniejszy niż na 38 m, bo trasa przechodziła przez jedną ścianę gipsowo-kartonową mniej. Zasięg ten z nadwyżką pokrywa typowe mieszkanie czy dom, co potwierdza zasadność architektury z jedną bramką.

== Zakłócenia sąsiedniokanałowe – nadajnik i odbiornik blisko
Przy stałej odległości $d_"TX–RX"$ zbliżano nadajnik zakłócający do odbiornika (@rys:zaklocenia[rys.]). Wynikiem jest najmniejsza odległość $d_min$, przy której cała seria jest odebrana bezbłędnie. Przed każdą serią odbiornik mierzy RSSI na kanałach −2…+2, co daje moc zakłócenia i stosunek C/I przy $d_min$. Moduł Grove (mostek UART, 57600 b/s) jest za wolny, by nadawać ramka za ramką, dlatego zakłócaczem jest NUCLEO, a sygnałem użytecznym moduł Grove.

#rys("4.4-zaklocenia-uklad", [Układ pomiaru zakłóceń sąsiedniokanałowych], szer: 75%) <rys:zaklocenia>

#figure(
  tabela(
    (auto, auto, auto, auto, auto, auto),
    (left, right, right, right, right, right),
    ([Odstęp], [$f_"zakł"$ [MHz]], [$d_"zakł"$ [m]], [Odebrane], [PER [%]], [RSSI zakł. [dBm]]),
    [−1], [868,2], [4], [18/50], [64], [−21,2],
    [−1], [868,2], [16], [28/50], [44], [−34,7],
    [+1], [868,4], [4], [29/50], [42], [−25,9],
    [+1], [868,4], [16], [32/50], [36], [−44,9],
    [−2], [868,1], [4], [0/50], [100], [−29,3],
    [+2], [868,5], [4], [1/50], [98], [−25,1],
    [+2], [868,5], [16], [1/50], [98], [−52,1],
  ),
  caption: [Zakłócenia, nadajnik i odbiornik blisko ($d_"TX–RX"$ = 1,5 m, sygnał ok. −23 dBm)],
) <tab:zaklocenia-blisko>

Zakłócaczem jest NUCLEO (`lab_meas`, 14 dBm, ramki 60 B jedna za drugą), a sygnałem użytecznym moduł Grove, bo mostek UART (57600 b/s) jest za wolny, by nadawać ramka za ramką. Odbiór był zakłócony na całej długości korytarza (4–16 m), więc $d_min$ > 16 m dla obu odstępów. Nawet na 16 m, gdzie sygnał był o 29 dB silniejszy od zakłócenia (kanał +2), prawie wszystkie ramki przepadły. Powodem jest to, że zakłócacz nadaje ramki w tym samym formacie co system, więc odbiornik bierze je za własne, odbiera je i w tym czasie gubi ramki od nadajnika. W tabeli ±2 przeszkadza bardziej niż ±1, ale kanały ±1 mierzono kilka godzin później. Wadliwy przycisk zmiany kanału wymagał przeprogramowania nadajnika, a zakłócacz działał wtedy już słabiej; po południu kanał −1 na 4 m też dawał PER 100 %. Różnica wynika więc raczej z pory pomiaru niż z odstępu kanałów.

== Zakłócenia sąsiedniokanałowe – nadajnik i odbiornik daleko
Słaby sygnał użyteczny (odległość równoważna ≈ 15 m) uzyskano, zmniejszając moc modułu Grove do 2 dBm (sygnał −46 dBm); fizycznie nadajnik i odbiornik dzieliły 2 m (ograniczenie kabla).

#figure(
  tabela(
    (auto, auto, auto, auto, auto, auto),
    (left, right, right, right, right, right),
    ([Odstęp], [$f_"zakł"$ [MHz]], [$d_"zakł"$ [m]], [Odebrane], [PER [%]], [RSSI zakł. [dBm]]),
    [+2], [868,5], [4], [50/50], [0], [−25,4],
    [+2], [868,5], [16], [50/50], [0], [−46,6],
  ),
  caption: [Zakłócenia, nadajnik i odbiornik daleko (sygnał −46 dBm, równow. ≈ 15 m)],
) <tab:zaklocenia-daleko>

Tym razem zakłócacz nie zakłócił odbioru (PER 0), mimo słabego sygnału użytecznego i silnego zakłócenia. Kontrolnie powtórzono pomiar przy pełnej mocy Grove (14 dBm) i też wyszło PER 0, choć po południu w takim samym układzie PER wynosił 98 %. Bramka widziała sygnał zakłócacza, ale nie odebrała żadnej jego ramki (0 w 7 s, po południu 92). Skuteczność zakłócacza malała w ciągu dnia: po południu PER 94–100 %, około 21:20 PER 36–64 %, a od ok. 21:40 brak zakłóceń. Dokładnej przyczyny nie ustalono; między sesjami bramka była restartowana, a nadajnik kilka razy przeprogramowany. Dlatego powtarzalnej $d_min$ dla zadania 4 nie wyznaczono.

== Wnioski dla projektu protokołu <sec:wnioski-lacze>
Wnioski z pomiarów i z uruchamiania na sprzęcie oraz wynikające z nich decyzje projektowe zestawiono w tabeli @tab:wnioski-lacze[].

#figure(
  tabela(
    (1fr, 1fr),
    (left, left),
    ([Obserwacja], [Decyzja w projekcie]),
    [zasięg NLOS: odbiór do 45 m, $d_max$ ≈ 80 m z modelu], [jedna bramka, gwiazda zamiast mesh],
    [zakłócacz nadający ramki w formacie systemu blokuje odbiór na całej trasie (> 16 m); skuteczność zmieniała się w ciągu dnia], [5 kanałów co 100 kHz i skakanie; uwierzytelnianie ramek (MIC); alarm zagłuszania],
    [płytki obok siebie odbierają się w nasyceniu (RSSI 0 dBm)], [testy przy odległości ≥ 1–2 m],
    [kanał sąsiedni wyzwala preambułę bez synchronizacji i blokuje odbiornik], [restart odbiornika po 4 ms; kopie JOIN_REQ co 40 ms],
    [AGC zostawia minimalne LNA po silnej ramce (ok. −48 dB)], [zapis `RegLna` po każdej ramce],
    [tło ok. −92…−100 dBm], [alarm zagłuszania: tło + 20 dB przez > 1 s],
  ),
  caption: [Wnioski z badania łącza],
) <tab:wnioski-lacze>

#pagebreak()

= Protokół radiowy <sec:protokol>

== Architektura sieci radiowej
Sieć radiowa to gwiazda z bramką jako koordynatorem (@rys:architektura[rys.]); czujniki nie komunikują się ze sobą. Adresy są 16-bitowe: `0x0000` to bramka, a `0x0001`–`0xFFFE` to czujniki. Identyfikator instalacji `net_id` = `0x5A` tylko filtruje obce ramki. Stałe protokołu są w `common/rg_protocol.h`. Zgodność implementacji w C i w Pythonie sprawdzają wspólne wektory testowe (`common/rg_test_vectors.h`). Liczby zapisuje się w kolejności big-endian.

== Warstwa fizyczna
Parametry warstwy fizycznej zestawiono w tabeli @tab:phy[]. Czas nadawania ramki wynosi:

$ T_"air" = ((5 + 3 + 1 + 44 + 2) dot 8 " b") / (50 " kb/s") approx "8,8 ms" $ <eq:toa>

#figure(
  tabela(
    (auto, 1fr),
    (left, left),
    ([Parametr], [Wartość]),
    [kanały], [868,1–868,5 MHz co 100 kHz; kanał spotkań 868,3 MHz],
    [modulacja], [2-FSK, 50 kb/s, dewiacja ±25 kHz, pasmo odbiornika 50 kHz; 14 dBm],
    [pakiet], [preambuła 5 × `0xAA`, synchronizacja `C1 94 C1`, długość, 44 B ramki, CRC-16 CCITT, wybielanie PN9],
    [cykl pracy], [≤ 1 % w podpaśmie; wiadro żetonów 10 ms/s, pojemność 2 s],
  ),
  caption: [Parametry warstwy fizycznej],
) <tab:phy>

FSK wybrano zamiast LoRa, której ramka jest ok. 10 razy dłuższa: krótka ramka pozwala często odpytywać czujniki, a od tego zależy czas wykrycia sabotażu. Parametry radia są stałe i jawne, bo ich zmiana nie ukryje niczego przed SDR. CRC odsiewa przekłamania, a integralność zapewnia MIC. Korekcji błędów nie ma, bo przy zagłuszaniu błędy są paczkowe, a ponowienie jest tańsze. Jeden czujnik zajmuje 0,18 % czasu, a przy $T_"poll"$ = 60 s bramka obsłuży ok. 50 czujników.

== Struktura ramki <sec:ramka>
Ramka ma zawsze 44 B (@rys:ramka[rys.], @tab:ramka[tab.]). Bajty 0–10 są danymi dodatkowymi (AAD) szyfru AES-128-CCM @rfc3610, czyli są jawne, ale uwierzytelnione. Pole `ttl` jest niechronione, bo musi je zmieniać przyszły przekaźnik; odbiorca odrzuca `ttl` > 2. Ramki JOIN_REQ (`cls` = 0) i JOIN_ACK (1) chroni klucz czujnika $K_"node"$, a DATA (2) klucz sesyjny $K_s$.

#rys("5.3-ramka", [Pakiet radiowy, ramka i ładunek DATA]) <rys:ramka>

#figure(
  tabela(
    (auto, auto, 1fr),
    (right, left, left),
    ([Bajty], [Pole], [Opis]),
    [0], [`ver`, `cls`], [wersja (4 b, równa 1), klasa ramki (4 b)],
    [1], [`net_id`], [identyfikator instalacji],
    [2–5], [`src`, `dst`], [adres nadawcy, adres odbiorcy],
    [6–9], [`fcnt`], [licznik ramek nadawcy w sesji (w JOIN 0)],
    [10], [`sid`], [identyfikator sesji (w JOIN 0)],
    [11], [`ttl`], [liczba przekazań, poza AAD],
    [12–35], [ładunek], [szyfrowany (@tab:ladunki[tab.])],
    [36–43], [MIC], [znacznik AES-CCM],
  ),
  caption: [Pola ramki],
) <tab:ramka>

#figure(
  tabela(
    (auto, 1fr),
    (left, left),
    ([Element], [Zawartość (rozmiar w bajtach)]),
    [JOIN_REQ], [`nonce_n` (8, jawny w AAD) ‖ UID MCU (12) ‖ wersja firmware (2) ‖ zera (2)],
    [JOIN_ACK], [`nonce_g` (8, jawny w AAD) ‖ echo `nonce_n` (8) ‖ $T_"poll"$ (2) ‖ flagi (1) ‖ `t_net` (4) ‖ zero (1)],
    [DATA], [typ (1) ‖ flagi (1) ‖ `t_ms`: czas od początku sesji (4) ‖ treść (18)],
    [nonce DATA], [`src` ‖ `dst` ‖ `fcnt` ‖ `cls` ‖ `sid` ‖ `00 00 00` (13)],
    [nonce JOIN], [`src` ‖ `dst` ‖ nonce JOIN (8) ‖ `cls` (13)],
  ),
  caption: [Ładunki ramek i nonce AES-CCM],
) <tab:ladunki>

Unikalność nonce w ramkach DATA zapewnia `fcnt`, bo ponowienie to nowa ramka z nowym licznikiem. W ramkach JOIN zapewnia ją losowy nonce. Nowy $K_s$ przy każdym JOIN pozwala liczyć `fcnt` od zera bez zapisu do Flash. Flagi czujnika to ARMED, LOCAL_ALARM, TAMPER, JAMMED, PENDING i RESPONSE, a flagi bramki ARMED (żądany stan) i HOP. Czujnik ustawia uzbrojenie według flagi bramki w każdej ramce, więc zgubiona komenda nie rozsynchronizuje stanu. Do pierwszego JOIN_ACK czujnik jest uzbrojony.

== Typy komunikatów
Typy wiadomości w ramkach DATA zestawiono w tabeli @tab:wiadomosci[]. Typ jest zaszyfrowany, a ramki mają stałą długość, więc podsłuch nie odróżni alarmu od odpowiedzi na POLL. Zdarzenia potwierdza się po `event_id`, bo każde ponowienie ma nowy `fcnt`; bramka odrzuca duplikaty.

#figure(
  tabela(
    (auto, auto, 1fr),
    (left, left, left),
    ([Typ (kod)], [Kierunek], [Treść; odpowiedź]),
    [EVENT (`0x01`)], [czujnik → bramka], [`event_id` (po starcie losowy), 1–6 impulsów: czas pierwszego (ms sesji) i odstępy; ACK],
    [TAMPER (`0x02`)], [czujnik → bramka], [`event_id`, stan obudowy, czas zmiany; ACK],
    [STATUS (`0x03`)], [czujnik → bramka], [`poll_fcnt` (wyzwanie), liczniki, RSSI odpytania, tło RF, czas pracy],
    [ACK (`0x10`)], [obie strony], [`fcnt` i `event_id` potwierdzanej ramki],
    [POLL (`0x11`)], [bramka → czujnik], [pusta (wyzwaniem jest `fcnt`); STATUS albo zaległe zdarzenie],
    [CMD (`0x12`)], [bramka → czujnik], [ARM, DISARM, IDENTIFY (czas), REKEY; ACK],
  ),
  caption: [Typy wiadomości w ramkach DATA],
) <tab:wiadomosci>

== Diagramy sekwencji
=== Dołączenie węzła <sec:join>
Przebieg dołączenia przedstawia rysunek @rys:seq-join[].
+ Czujnik wysyła JOIN_REQ serią 5 kopii co 40 ms, po jednej na kanał, z ostatnią na kanale spotkań, bo nie wie, gdzie słucha bramka.
+ Bramka sprawdza MIC, UID i świeżość `nonce_n`, odpowiada JOIN_ACK i tworzy sesję oczekującą.
+ Czujnik przyjmuje JOIN_ACK tylko z echem swojego nonce, co uwierzytelnia bramkę.
+ Obie strony wyznaczają $K_s$ (@eq:kdf[wzór]), a pierwszy STATUS potwierdza sesję.

Do potwierdzenia ważna jest stara sesja, więc powtórzony JOIN_REQ nie zrywa łącza. Ponowienia JOIN mają odstęp rosnący od 2 do 30 s.

#rys("5.5a-sekwencja-join", [Dołączenie czujnika (JOIN)], szer: 85%) <rys:seq-join>

=== Odpytywanie i nadzór łącza
Bramka wysyła POLL co 5 s, a czujnik odpowiada ramką STATUS albo zaległym zdarzeniem. Po 3 odpytaniach bez odpowiedzi bramka podnosi `supervision_lost`, a po pierwszej odpowiedzi `supervision_restored`. Czujnik bez POLL przez 3 okresy dołącza ponownie.

=== Zdarzenie z potwierdzeniem
Czujnik wysyła zdarzenie i czeka 250 ms na ACK (@rys:seq-zdarzenie[rys.]). Bramka odpowiada najwcześniej po 30 ms, bo czujnik tuż po nadaniu nie odbiera (@sec:problemy[rozdz.]). Bez ACK czujnik ponawia wysyłkę do 3 razy co 100–500 ms (TRNG), a potem dołącza zdarzenie do odpowiedzi na POLL. Zagłuszanie samych zdarzeń ich nie ukryje, a zagłuszanie odpowiedzi wywoła alarm nadzoru.

#rys("5.5c-sekwencja-zdarzenie", [Zdarzenie z potwierdzeniem], szer: 85%) <rys:seq-zdarzenie>

=== Polecenie z centrali
Backend publikuje komendę z unikalnym `cmd_id` i czasem wydania. Bramka odrzuca komendy starsze niż 30 s i powtórzone. Następnie wysyła CMD, czeka na ACK (z ponowieniami) i publikuje wynik: wykonana, odrzucona albo nieudana.

== Skakanie po kanałach i zegar sieciowy <sec:hop>
Protokół używa kanałów $f_k = "868,3 MHz" + (k - 2) dot "100 kHz"$, $k = 0, ..., 4$. Czas sieci $t_"net"$ bramki dzieli się na sloty 1 s, a kanał w slocie $n$ wyznacza AES z kluczem sieci $K_"hop"$:

```
kanał(n) = uint32_be( AES-128_K_hop( "RGHOP" ‖ n (4 B) ‖ 00 × 7 )[0..3] ) mod 5
```

Czujnik dostaje $t_"net"$ w JOIN_ACK i koryguje zegar przy każdej ramce bramki, najwyżej o 250 ms. Ogranicza to wpływ ramek opóźnionych przez atakującego. Zegar MSI czujnika spieszył się o 0,9 %, dlatego czujnik szacuje też tempo zegara (połowa błędu na ramkę, granica ±2 %). Po kilku odpytaniach nawet 6 zgubionych z rzędu nie wyprowadza go poza slot. Skakanie chroni dostępność, a nie poufność: SDR o paśmie ≥ 0,6 MHz widzi wszystkie kanały. Nie chroni też przed zagłuszaczem szerokopasmowym. Wyłącza je `RG_HOPPING=0`.

== Okna czasowe i retransmisje
Nikt nie nadaje bliżej niż 100 ms od granicy slotu. Bramka nadaje w przedziale 100–800 ms slotu, a czujnik w przedziale 100–900 ms. Odpowiedź spoza okna przepada i zastępuje ją kolejne POLL. Losowe odstępy ponowień i limit jednego JOIN na 2 s chronią budżet radiowy. Stałe czasowe są w `common/rg_protocol.h`.

== Komunikacja bramka–centrala <sec:mqtt>
Bramka łączy się z centralą protokołem MQTT 3.1.1 @mqtt311 po TLS 1.3 (port 8883) z certyfikatami obu stron. Nazwą użytkownika jest CN certyfikatu. Wiadomości to obiekty JSON (`"v": 1`, QoS 1, czas UTC) w tematach z tabeli @tab:mqtt[]. _Last Will_ `offline` pozwala centrali podnieść `gateway_offline`. Czasy sesji czujnika bramka zamienia na bezwzględne: $t_"abs" = t_"start sesji" + t_"ms" - "offset"$.

Alarmy łącza podnosi bramka: `supervision_lost` i `supervision_restored`, `jamming` i `jamming_cleared`, `auth_failures` (≥ 5 odrzuconych ramek od jednego adresu w minutę) oraz `uid_mismatch`. Alarmy ruchu podnosi centrala: `intrusion_fast` (≥ 3 impulsy w 2 s), `intrusion_slow` (≥ 6 w 60 s), `local_alarm`, `tamper` i `tamper_closed` oraz `gateway_offline` i `gateway_online`.

#figure(
  tabela(
    (auto, auto, 1fr),
    (left, left, left),
    ([Temat (`rg/v1/gw/{gw}/…`)], [Kierunek], [Zawartość]),
    [`status`], [→ centrala, retained], [stan bramki, tło RF, zagłuszane kanały, liczniki; _Last Will_],
    [`node/{node}/event`], [→ centrala], [impulsy z czasami bezwzględnymi albo stan obudowy],
    [`node/{node}/status`], [→ centrala], [stan łącza, RSSI w obu kierunkach, tło, liczniki],
    [`alarm`], [→ centrala], [rodzaj alarmu, czujnik, szczegóły],
    [`cmd`, `cmd/result`], [→ bramka, → centrala], [`cmd_id`, czujnik, akcja, czas wydania; wynik],
  ),
  caption: [Tematy MQTT],
) <tab:mqtt>

#pagebreak()

= Bezpieczeństwo systemu <sec:bezpieczenstwo>

== Model zagrożeń <sec:zagrozenia>
Model zagrożeń zestawiono w tabeli @tab:zagrozenia[]. Każde zagrożenie ma przeciwdziałanie, priorytet MoSCoW (M – konieczne, S – powinno być, C – może być) i przypadek testowy T1–T27 z `docs/05-testy.md`. Wszystkie przeciwdziałania wdrożono, z wyjątkiem oznaczonych jako niewdrożone. Zabezpieczenia kanałów komunikacji podsumowuje tabela @tab:kanaly[].

#figure(
  tabela(
    (auto, 1fr, 1fr, auto, auto),
    (left, left, left, center, left),
    ([Nr], [Zagrożenie], [Przeciwdziałanie], [Prio], [Test]),
    [Z1], [podsłuch treści], [AES-128-CCM], [M], [T1],
    [Z2], [analiza ruchu], [szyfrowany typ, stała długość (widoczna chwila nadania)], [M], [T2],
    [Z3], [podszycie się pod czujnik], [MIC z $K_s$, klucz osobny dla czujnika], [M], [T5, T10],
    [Z4], [podszycie się pod bramkę], [wzajemne uwierzytelnienie w JOIN, MIC], [M], [T6, T9],
    [Z5], [modyfikacja ramki], [MIC], [M], [T5],
    [Z6], [powtórzenie ramki], [`fcnt`, sesje], [M], [T3, T4],
    [Z7], [zagłuszenie i odtworzenie (RollJam)], [znacznik czasu, okno ±2 s], [M], [T7],
    [Z8], [powtórzenie JOIN_REQ], [stara sesja ważna do potwierdzenia nowej; limit JOIN], [M], [T8],
    [Z9], [zagłuszanie ciągłe], [nadzór łącza, monitor tła RF], [M], [T13, T14],
    [Z9a], [zagłuszanie jednego kanału], [skakanie po 5 kanałach ($K_"hop"$)], [S], [T12],
    [Z9b], [ogłuszenie odbiornika silną ramką], [restart odbiornika z zapisem `RegLna`], [S], [T16],
    [Z10], [zagłuszanie selektywne], [stała długość; zdarzenia w odpowiedziach na POLL], [M], [T15],
    [Z11], [wyczerpanie budżetu radiowego], [limit prób, losowe odstępy, licznik cyklu pracy], [S], [T17],
    [Z12], [otwarcie obudowy], [styk sabotażowy, zdarzenie TAMPER], [M], [T24],
    [Z13], [usunięcie czujnika], [nadzór łącza], [M], [T25],
    [Z14], [odczyt klucza przez SWD], [klucz osobny dla czujnika; RDP 1 (niewdrożone)], [S], [T26],
    [Z15], [klonowanie czujnika], [UID przypięty w bramce; SAES (niewdrożone)], [C], [T27],
    [Z16], [fałszywa bramka albo broker], [mTLS z własnym CA, ACL według CN], [M], [T18],
    [Z17], [utrata bramki], [_Last Will_, alarm w centrali], [M], [T23],
    [Z18], [wstrzyknięcie albo powtórzenie komendy], [ACL, `cmd_id`, ważność 30 s], [S], [T19],
    [Z19], [nieuprawniony dostęp do panelu], [HTTPS, argon2id, limit prób], [S], [T20, T21],
    [Z20], [przejęcie hosta przez sieć], [tylko SSH z kluczem; osobne konta; firewall GCP (niewdrożony)], [S], [T22],
    [Z21], [wyciek sekretów], [sekrety poza repozytorium i obrazami], [M], [–],
    [Z22], [zniekształcone ramki (fuzzing)], [ścisła walidacja przed odszyfrowaniem], [M], [T11],
    [Z23], [wymuszenie starszej wersji], [wersja w AAD i w tematach MQTT], [M], [T11],
  ),
  caption: [Model zagrożeń],
) <tab:zagrozenia>

#figure(
  tabela(
    (auto, 1fr, 1fr, 1fr),
    (left, left, left, left),
    ([Cecha], [Czujnik–bramka], [Bramka–centrala], [Operator–panel]),
    [poufność, integralność], [AES-128-CCM ($K_s$), MIC 8 B], [TLS 1.3], [TLS],
    [uwierzytelnienie], [wzajemne w JOIN ($K_"node"$), potem MIC], [certyfikaty obu stron (ECDSA P-256, własne CA)], [certyfikat serwera; hasło operatora (argon2id)],
    [autoryzacja], [klucz osobny dla czujnika, UID], [ACL według CN], [sesja; komendy tylko przez backend],
    [ochrona przed powtórzeniem], [`fcnt`, sesje, czas ±2 s], [TLS; `cmd_id`, ważność 30 s], [TLS, token sesji],
  ),
  caption: [Zabezpieczenia kanałów komunikacji],
) <tab:kanaly>

== Łącze czujnik–bramka
=== Szyfrowanie i uwierzytelnienie
Ramki chroni AES-128 @fips197 w trybie CCM @rfc3610 @nist80038c (jak w IEEE 802.15.4 i BLE). GCM odrzucono, bo przy krótkim znaczniku traci bezpieczeństwo @nist80038d. MIC ma 8 B. Przy limicie 1 % atakujący nada najwyżej ok. $"3,6" dot 10^7$ ramek rocznie, co daje

$ P_"podr" <= N / 2^64 approx ("3,6" dot 10^7) / ("1,8" dot 10^19) approx 2 dot 10^(-12) $ <eq:podrobienie>

a 5 błędnych ramek na minutę daje alarm `auth_failures`. Podpisu nie użyto, bo ECDSA ma 64 B, więcej niż ramka. Odbiorca najpierw sprawdza ramkę bez klucza (długość, `net_id`, wersja, adresy, sesja, licznik), potem MIC, a na końcu treść i czas. Stan sesji zmienia się dopiero po przyjęciu ramki.

=== Dołączenie węzła i klucze sesyjne
Każdy czujnik ma własny klucz $K_"node"$ (16 B), używany tylko w JOIN. Klucz sesyjny wyznaczają obie strony (HMAC-SHA256 @rfc2104), a $K_s$ to bajty 0–15 wyniku, `sid` bajt 16:

$ "out" = "HMAC-SHA256"(K_"node", "RG1" ‖ "adres" ‖ "nonce"_n ‖ "nonce"_g) $ <eq:kdf>

Liczniki zaczynają się od zera bez zapisu do Flash, ramki sprzed restartu tracą ważność, a uwierzytelnienie jest wzajemne. Bramka pamięta 64 ostatnie `nonce_n`, przyjmuje jeden JOIN na 2 s i porównuje UID z przypiętym (`uid_mismatch`). Niepotwierdzona sesja wygasa po 60 s.

=== Ochrona przed powtórzeniem <sec:replay>
Przed powtórzeniem w sesji chroni `fcnt`, osobny dla kierunku, przyjmowany tylko rosnący i wchodzący do nonce. Między sesjami chroni nowy $K_s$, a przed podstawieniem starej odpowiedzi `poll_fcnt`. Przed atakiem RollJam @kamkar (zagłuszenie, nagranie, późniejsze odtworzenie) chroni czas sesji $t_"ms"$ w każdej ramce DATA. Odbiorca wymaga $abs("skew" - "offset") <= "2 s"$, gdzie $"skew" = t_"ms" - t_"lok"$, i śledzi dryf: $"offset" <- "offset" + ("skew" - "offset") \/ 8$. Odtworzenie po ponad 2 s jest odrzucane, a czujnik sam ponawia zdarzenie z oryginalnym czasem impulsów.

=== Ochrona przed zagłuszaniem <sec:zagluszanie>
Zagłuszenia nie da się zablokować, dlatego system je wykrywa:
- nadzór łącza: `supervision_lost` po 15–20 s;
- monitor tła RF: bramka co 100 ms mierzy RSSI, a tłem jest 10. percentyl z ok. 10 min. Tło + 20 dB przez > 1 s bez poprawnej ramki daje `jamming` z listą kanałów. W czasie alarmu tło jest zamrożone;
- czujnik mierzy tło tak samo i ustawia flagę JAMMED na 60 s.

Skakanie chroni przed zagłuszaczem jednokanałowym, a zdarzenia w odpowiedziach na POLL przed zagłuszaniem selektywnym. AGC układu SX1276 po silnej ramce zostawia minimalne LNA (ok. −48 dB czułości). Dlatego obie strony po każdej ramce zapisują `RegLna`. Bramka restartuje też odbiornik, jeśli po preambule przez 4 ms nie ma synchronizacji.

== Łącze bramka–centrala
Kanał chroni TLS 1.3 @rfc8446 z certyfikatami X.509 @rfc5280 obu stron (ECDSA P-256, własne CA). ACL brokera dopuszcza bramkę tylko do jej tematów (`rg/v1/gw/%u/…`, `%u` = CN), a komendy może publikować tylko backend. Bramka łączy się wyłącznie wychodząco i weryfikuje komendy (`cmd_id`, 30 s). Usługa działa jako `rg-gw` w systemd z `ProtectSystem=strict` i `NoNewPrivileges=yes`, bez uprawnień i z dostępem tylko do `/dev/spidev0.0`. SSH przyjmuje tylko klucze.

== Panel WWW
Panel działa tylko po HTTPS (Caddy) z nagłówkami HSTS, CSP i `X-Frame-Options: DENY`. Hasła są przechowywane jako argon2id @rfc9106, a 5 nieudanych prób blokuje logowanie z danego IP na 5 min. Token sesji jest w ciasteczku `HttpOnly`, `Secure`, `SameSite=Strict`, a baza przechowuje tylko jego skrót. Backend jest osiągalny tylko przez Caddy.

== Dystrybucja kluczy <sec:klucze>
Sekrety powstają na laptopie administratora w `secrets/` (prawa 0600, poza repozytorium; @tab:klucze[tab.]). $K_"node"$ i $K_"hop"$ trafiają do czujnika w firmware przez SWD, a do bramki w `nodes.json` przez SSH; nigdy nie pojawiają się w eterze. Klucz CA nie opuszcza laptopa. Na bramkę trafiają tylko `nodes.json`, `ca.crt` oraz certyfikat i klucz bramki.

#figure(
  tabela(
    (auto, auto, 1fr, 1fr, auto),
    (left, left, left, left, left),
    ([Klucz], [Rozmiar], [Generuje], [Przechowywany], [Ważność]),
    [$K_"node"$], [16 B], [`provision_node.py`], [Flash czujnika; `nodes.json` w bramce], [do rotacji],
    [$K_s$], [16 B], [obie strony (KDF)], [tylko RAM], [sesja, ≤ 24 h],
    [$K_"hop"$], [16 B], [`provision_node.py`], [Flash czujników; `nodes.json`], [do wymiany],
    [klucz CA], [P-256], [`gen_pki.py`], [tylko laptop administratora], [3 lata],
    [klucze TLS], [P-256], [`gen_pki.py`], [centrala; bramka `/etc/roller-guard`], [1 rok],
    [hasła panelu], [–], [`add_panel_user.py`], [skróty argon2id w `users.json`], [do zmiany],
  ),
  caption: [Klucze systemu],
) <tab:klucze>

== Przechowywanie kluczy <sec:przechowywanie>
$K_s$ istnieje tylko w RAM. W bramce sekrety leżą w `/etc/roller-guard` (właściciel `rg-gw`, prawa 0600), w centrali są montowane tylko do odczytu, a w GCP trafią do Secret Manager. Słabe punkty są dwa. Bez RDP klucze czujnika można odczytać przez SWD; klucz osobny ogranicza skutki, ale $K_"hop"$ jest wspólny. Root na bramce daje klucze wszystkich czujników.

== Sprzętowe mechanizmy bezpieczeństwa MCU <sec:mcu>
Wymagane były dwa mechanizmy, a czujnik używa czterech bloków STM32U545 @rm0456 (@tab:mcu[tab.]). Samotest przy starcie (25 sprawdzeń, m.in. RFC 3610, RFC 4231 @rfc4231, TRNG, zgodność z bramką) przy błędzie blokuje nadawanie. RDP nie włączono, bo utrudnia debugowanie; można je włączyć bajtami opcji przed przekazaniem.

#figure(
  tabela(
    (auto, 1fr, auto),
    (left, left, left),
    ([Peryferium], [Zastosowanie], [Stan]),
    [RNG (TRNG)], [`nonce_n`, odstępy ponowień, początkowy `event_id`], [używany],
    [AES], [AES-CCM ramek (5,4 ms na ramkę), wyznaczanie kanału], [używany],
    [HASH], [HMAC-SHA256 w KDF], [używany],
    [UID (96 b)], [tożsamość w JOIN, przypięta w bramce], [używany],
    [RDP poziom 1], [blokada odczytu Flash przez SWD], [niewłączony],
    [SAES (DHUK)], [owinięcie kluczy kluczem sprzętowym], [rozwój],
  ),
  caption: [Sprzętowe mechanizmy bezpieczeństwa STM32U545],
) <tab:mcu>

== Możliwe rozszerzenia <sec:rozszerzenia>
TPM 2.0 przy Raspberry Pi (niezrealizowany) mógłby przechowywać klucz TLS bramki bez możliwości eksportu i szyfrować rejestr kluczy czujników. Pozostałe rozszerzenia to RDP i SAES, provisioning przez ECDH, bramka bez kluczy z kryptografią w centrali (jak w LoRaWAN @lorawan), druga bramka i _secure boot_.

#pagebreak()

= Implementacja
Kod jest w jednym repozytorium: `common/` (nagłówki i wektory wspólne dla C i Pythona), `node/`, `gateway/`, `central/`, `tools/`, `docs/` i `secrets/` (poza repozytorium).

== Oprogramowanie czujnika
Firmware napisano w C, bez RTOS. Kod STM32CubeMX jest oddzielony od aplikacji `apps/roller_node.c` i modułów. Są to `rg_proto` (ramki, sesja, zegar sieci; niezależny od sprzętu), `rg_crypto` (AES-CCM, HMAC, TRNG, UID), `rg_selftest`, `rg_radio` (rfm95, kanały, tło RF) oraz `sensor`, `ui` i `console`. Pętla główna obsługuje przyciski, ramki, ponowienia, okna nadawania i nadzór. Czasy z `HAL_GetTick` porównuje się z uwzględnieniem przepełnienia.

== Oprogramowanie bramki
Bramkę napisano w Pythonie 3.13. Warstwa `proto/` nie zależy od radia ani od sieci. Rdzeń `service/gateway.py` (sesje, odpytywanie, nadzór, zdarzenia, komendy, alarmy) używa interfejsu radia z dwiema implementacjami: sterownikiem SX1276 i symulowanym eterem z wirtualnymi czujnikami. Na symulowanym eterze działają testy scenariuszy ataków. Pozostałe moduły to `noise.py` (zagłuszanie), `registry.py` i `uplink.py` (MQTT). Bramka działa jako usługa systemd `roller-guard-gateway`.

== Centrala
Centralę tworzą kontenery Mosquitto, FastAPI i Caddy. Backend waliduje wiadomości bramek i zapisuje je przez SQLAlchemy (SQLite, w GCP PostgreSQL). Stosuje też reguły `intrusion_fast` i `intrusion_slow` do impulsów z ostatnich 2 min (po rozbrojeniu tylko historia) i rozsyła zmiany przez WebSocket. Panel (React, TypeScript, Tailwind CSS) pokazuje stan bramek i czujników, alarmy, historię zdarzeń z werdyktem analizy i komendy.

#uzupelnij[zrzut ekranu panelu operatora]

== Narzędzia
Narzędzia w `tools/` zapisują sekrety tylko w `secrets/`. `gen_pki.py` tworzy CA i certyfikaty, `provision_node.py` klucze czujnika, przypięcie UID i nagłówek C, a `add_panel_user.py` konta panelu. `deploy_gateway.sh` wdraża bramkę, a `check_broker.py` testuje mTLS i ACL.

#pagebreak()

= Testy i weryfikacja <sec:testy>

== Testy jednostkowe i samotest
Testy automatyczne (@tab:testy-auto[tab.]) obejmują scenariusze ataków w symulowanym eterze. Samotest czujnika sprawdza, że z tych samych danych czujnik buduje bajt w bajt te same ramki, klucze i kanały co bramka. Testy z SDR wykona zespół przejmujący (@sec:testujacy[rozdz.]).

#figure(
  tabela(
    (auto, auto, 1fr),
    (left, right, left),
    ([Zestaw], [Testy], [Zakres]),
    [`test_join_session.py`], [56], [JOIN, sesje, powtórzenia, znacznik czasu],
    [`test_gateway.py`], [37], [15 scenariuszy w symulowanym eterze (RollJam, bit-flip, fałszywy JOIN, zagłuszanie, restart, komendy, straty), ze skakaniem i bez],
    [`test_crypto.py`], [35], [AES-CCM, HMAC-SHA256 (RFC 3610, RFC 4231)],
    [`test_frame_messages.py`], [24], [ramka, wiadomości],
    [`test_hop.py`], [18], [kanały, dryf zegara 0,9 %, zgubione odpytania],
    [pozostałe testy bramki], [11], [zagłuszanie, strażnicy SX1276, stałe C i Pythona, wektory],
    [`test_backend.py`], [18], [walidacja MQTT, analiza, alarmy, logowanie, API],
    [samotest czujnika], [25], [RFC, TRNG, zgodność z bramką, zmiana bajtu, RollJam],
  ),
  caption: [Testy automatyczne (wszystkie przechodzą)],
) <tab:testy-auto>

== Testy na sprzęcie
=== Test długotrwały <sec:test-dlugi>
Test trwał 45 min (14.12.2026) w konfiguracji docelowej, ze skakaniem i po wszystkich poprawkach. Płytki leżały blisko siebie (RSSI −4…−29 dBm), co utrudnia odbiór przez nasycenie i przecieki z kanałów sąsiednich. Bramka obsłużyła 471 odpytań bez utraty nadzoru, ponownego JOIN, odrzuconej ramki i błędu CRC. Korekta zegara sieci wynosiła −6…+4 ms na odpytanie, a POLL był odbierany w fazie 109–768 ms slotu, czyli w oknie bramki.

=== Testy funkcjonalne
Wyniki testów funkcjonalnych zestawiono w tabeli @tab:testy-funkcjonalne[]. Utratę łącza sprawdzają testy F9 i F10. Alarm wystąpił po 18 s, czyli po 3 okresach odpytywania i fazie bieżącego okresu. Po ponownym włączeniu czujnik dołącza z nowym $K_s$. Zagłuszanie sprawdzono tylko w symulacji; na sprzęcie sprawdzi je zespół testujący (T12–T17).

#figure(
  tabela(
    (auto, 1fr, 1fr),
    (left, left, left),
    ([Nr], [Scenariusz: oczekiwany wynik], [Wynik]),
    [F1], [start czujnika: samotest OK, JOIN], [JOIN w pierwszej serii],
    [F2], [praca: POLL i STATUS co 5 s], [471/471],
    [F3], [B1 raz: zdarzenie bez alarmu], [zgodny],
    [F4], [B1 3× w 2 s (uzbrojony): `intrusion_fast`], [zgodny],
    [F5], [B2: `tamper`, ponownie `tamper_closed`], [zgodny],
    [F6], [zdarzenia B1 i B2: każde z ACK], [35/35 (5 po 1 ponowieniu); ACK ok. 48 ms],
    [F7], [DISARM, ARM, IDENTIFY z panelu], [potwierdzone w 47–242 ms],
    [F8], [3 impulsy w 2 s przy rozbrojeniu: brak alarmu], [zgodny],
    [F9], [odłączenie czujnika: `supervision_lost`], [po 18 s],
    [F10], [ponowne podłączenie: JOIN, `supervision_restored`], [JOIN po 1,6 s],
    [F11], [zatrzymanie bramki: `gateway_offline`], [#uzupelnij[czas]],
  ),
  caption: [Testy funkcjonalne na sprzęcie],
) <tab:testy-funkcjonalne>

== Wykryte problemy i poprawki <sec:problemy>
Pierwszy, 5-godzinny test przed poprawkami dał 20 utrat nadzoru i 65 ponownych JOIN. Przyczyny i poprawki zestawiono w tabeli @tab:problemy[]. Poprawki bramki i zegara objęto testami automatycznymi.

#figure(
  tabela(
    (1fr, 1fr, 1fr, auto),
    (left, left, left, left),
    ([Objaw], [Przyczyna], [Poprawka], [Efekt]),
    [fałszywe utraty nadzoru], [wyścig czasu w pętli czujnika], [odświeżenie czasu po odbiorze], [20 w 5 h → 0],
    [utrata synchronizacji skakania], [zegar czujnika +0,9 %], [szacowanie tempa zegara], [−45 → −6…+4 ms],
    [bramka nie odbiera JOIN_REQ], [kanał sąsiedni blokuje odbiornik], [restart po 4 ms], [0/27 → 27/27],
    [gubione ACK], [czujnik nie odbiera tuż po nadaniu], [odpowiedź po ≥ 30 ms], [7/11 → 8/8],
    [tło −65 dBm, fałszywe `jamming`], [AGC zostawia minimalne LNA], [zapis `RegLna`], [tło −95 dBm],
    [czujnik gubi odpowiedź], [standby po nadaniu (rfm95)], [`Radio.Rx(0)` po nadaniu], [odbierane],
    [HardFault w rfm95], [DIO przerywa timer RTC], [równe priorytety], [brak awarii],
  ),
  caption: [Problemy wykryte na sprzęcie],
) <tab:problemy>

== Scenariusz demonstracji <sec:demo>
Demonstracja (etap 6a) przebiega według testów F1–F11, opcjonalnie z podglądem SDR (stała długość ramek, zmiana kanału co 1 s).

#uzupelnij[data i przebieg prezentacji]

#pagebreak()

= Instrukcja uruchomienia <sec:instrukcja>
W wariancie A system jest skonfigurowany i wystarczy uruchomić centralę. Wariant B, z własnymi sekretami i wszystkimi krokami, jest zalecany do testów białoskrzynkowych.

== Wymagania sprzętowe i programowe
Potrzebne są:
- laptop: uv, Docker z Compose v2, cmake, ninja, arm-none-eabi-gcc, probe-rs;
- Raspberry Pi: Debian 13, SPI (`dtparam=spi=on`), uv, SSH z kluczem i `sudo`;
- NUCLEO-U545RE z nakładką PW.

Wykorzystywane porty to 8883/TCP (MQTT, mTLS), 443/TCP (panel) i 22/TCP (SSH).

== Przygotowanie kluczy i certyfikatów
```bash
uv run tools/gen_pki.py --host 192.168.88.254              # CA i certyfikaty; --host = adres centrali (SAN)
uv run tools/provision_node.py --addr 1 --name okno-salon  # K_node czujnika 0x0001 i K_hop
uv run tools/add_panel_user.py admin --generate            # hasło w secrets/central/admin.password
```

Rozmieszczenie sekretów podaje tabela @tab:sekrety[].

#figure(
  tabela(
    (auto, 1fr),
    (left, left),
    ([Plik w `secrets/`], [Trafia do]),
    [`pki/ca.key`], [nigdzie (zostaje na laptopie)],
    [`pki/ca.crt`], [centrala, bramka, przeglądarka],
    [`pki/broker.*`, `panel.*`, `backend.*`], [centrala (tylko do odczytu)],
    [`pki/gw-01.*`, `nodes.json`], [bramka: `/etc/roller-guard`],
    [`nodes/node_0001.h`], [firmware czujnika],
    [`central/users.json`], [centrala],
  ),
  caption: [Sekrety i miejsca ich instalacji],
) <tab:sekrety>

== Uruchomienie centrali <sec:centrala-uruch>
```bash
cd central && cp .env.example .env && docker compose up -d --build
cd .. && uv run tools/check_broker.py     # broker odrzuca klienta bez certyfikatu, ACL działa
```

Panel jest dostępny pod `https://localhost`. Należy zaufać `secrets/pki/ca.crt` i zalogować się jako `admin` z hasłem z `secrets/central/admin.password`.

== Wdrożenie bramki
```bash
tools/deploy_gateway.sh birc@192.168.88.253 gw-01 192.168.88.254   # konto@RPi, CN bramki, broker
ssh birc@192.168.88.253 journalctl -u roller-guard-gateway -f
```

Kod trafia do `/opt/roller-guard`, a sekrety do `/etc/roller-guard` (prawa 0600). Konfigurację zawiera `/etc/roller-guard/gateway.env` (`RG_MQTT_HOST`, `RG_HOPPING`, `RG_POLL_INTERVAL_S`, `RG_ARMED_DEFAULT`, `RG_LOG_LEVEL`). Bez sprzętu bramkę uruchamia `uv run python -m service --sim` w katalogu `gateway/`.

== Programowanie czujnika
```bash
cd node/firmware && cmake --preset Debug -DRG_NODE=0001 && cmake --build build/Debug --target roller_node
probe-rs download --chip STM32U545RE build/Debug/roller_node.elf && probe-rs reset --chip STM32U545RE
```

Konsola ST-Link (115200 8N1) pokazuje na starcie UID i wynik samotestu. UID przypina się poleceniem `provision_node.py --addr 1 --uid <UID>`, po którym trzeba ponownie wdrożyć bramkę. Moduły AES, HASH i RNG włączono ręcznie w `Core/Inc/stm32u5xx_hal_conf.h`; po regeneracji w CubeMX trzeba je przywrócić.

== Weryfikacja działania <sec:weryfikacja>
Działanie sprawdza się krokami F1–F11 (@tab:testy-funkcjonalne[tab.]). Logi bramki pokazuje `journalctl -u roller-guard-gateway -f`, a logi centrali `docker compose logs -f backend broker`. Typowe problemy opisuje `docs/04-uruchomienie.md`. Najczęstsze z nich to klucze firmware i bramki z różnych katalogów `secrets/`, adres brokera spoza SAN i płytki za blisko siebie (RSSI 0 dBm).

== Informacje dla zespołu testującego <sec:testujacy>
Protokół (@sec:protokol[rozdz.]) i model zagrożeń (@sec:zagrozenia[rozdz.]) są jawne. Parametry do odbioru przez SDR (np. URH, GNU Radio, `rfcat`) podaje tabela @tab:sdr[]. Skutki ataków widać w panelu, w logu bramki (`DEBUG`: każda ramka), na konsoli czujnika (B3: liczniki odrzuceń) i w temacie MQTT `status`. Przypadki T1–T27 są w `docs/05-testy.md`. Znane ograniczenia (@sec:ograniczenia[rozdz.]) nie są odkryciami. W raporcie z testów zagłuszania należy podawać odległości.

#figure(
  tabela(
    (auto, 1fr),
    (left, left),
    ([Parametr], [Wartość]),
    [kanały], [868,1–868,5 MHz co 100 kHz, zmiana co 1 s; pasmo ≥ 0,6 MHz na 868,3 MHz obejmuje wszystkie],
    [modulacja, pakiet], [2-FSK 50 kb/s, ±25 kHz; 5 × `0xAA`, `C1 94 C1`, długość 44, CRC-16, PN9],
    [ruch], [POLL i STATUS co 5 s; po starcie 5 kopii JOIN_REQ co 40 ms, JOIN_ACK na 868,3 MHz],
  ),
  caption: [Dane dla zespołu testującego z SDR],
) <tab:sdr>

#pagebreak()

= Podsumowanie

== Zrealizowane cele
Powstał działający prototyp: czujnik, bramka i centrala z panelem (@tab:pokrycie[tab.]). Łącze radiowe ma AES-128-CCM z kluczami osobnymi dla czujników i sesyjnymi oraz ochronę przed powtórzeniem, także przed RollJam. Ma też nadzór łącza, wykrywanie zagłuszania i skakanie po kanałach. Kanał do centrali chroni mTLS z ACL. Implementacje w C i w Pythonie są zgodne bajt w bajt. Przeszły 181 + 18 testów automatycznych, 25 sprawdzeń samotestu i 45-minutowy test na sprzęcie bez straty ramki.

#figure(
  tabela(
    (auto, 1fr, auto, auto),
    (left, left, left, left),
    ([Etap], [Wymaganie], [Rozdział], [Stan]),
    [1], [rozpoznanie: role, architektura, potrzeby transmisyjne, wykonalność, chmura], [@sec:rozpoznanie[]], [zrealizowane],
    [2], [schematy, biblioteki, uruchomienie modułów, łączność radiowa], [@sec:sprzet[]], [zrealizowane],
    [3], [LOS, NLOS, zakłócenia ±1 i ±2 kanały], [@sec:lacze[]], […],
    [4], [ochrona obu kanałów, dystrybucja i przechowywanie kluczy], [@sec:bezpieczenstwo[]], [zrealizowane],
    [4], [≥ 2 mechanizmy MCU; TPM (opcjonalnie)], [@sec:mcu[], @sec:rozszerzenia[]], [4 mechanizmy; TPM: rozwój],
    [5], [sieć radiowa, ramka, diagramy sekwencji], [@sec:protokol[]], [zrealizowane],
    [6a], [demonstracja], [@sec:demo[]], […],
    [6b], [instrukcja uruchomienia], [@sec:instrukcja[]], [zrealizowane],
  ),
  caption: [Realizacja wymagań etapów],
) <tab:pokrycie>

== Ograniczenia <sec:ograniczenia>
Ograniczenia i ryzyka resztkowe zestawiono w tabeli @tab:ograniczenia[].

#figure(
  tabela(
    (1fr, 1fr),
    (left, left),
    ([Ograniczenie], [Skutek i możliwa poprawa]),
    [skakanie chroni dostępność, nie poufność], [SDR na całe pasmo widzi każdą ramkę; poufność zapewnia AES-CCM],
    [wolne skakanie (1 s)], [zagłuszacz szerokopasmowy przerywa łącze; działa nadzór i alarmy],
    [$K_"hop"$ wspólny dla instalacji], [wydobyty z czujnika pozwala przewidywać kanały, ale nie czytać ramek],
    [brak RDP], [odczyt kluczy przez SWD; poprawa: RDP 1 i SAES],
    [klucze czujników w bramce], [root bramki to wszystkie klucze; poprawa: klucze tylko w centrali],
    [widoczna chwila nadania zdarzenia], [analiza ruchu odróżni zdarzenie od odpowiedzi na POLL],
    [jedna bramka, jeden czujnik], [skalowalność wynika z projektu, nie z pomiaru; poprawa: druga bramka],
  ),
  caption: [Ograniczenia i ryzyka resztkowe],
) <tab:ograniczenia>

== Kierunki rozwoju
Najważniejsze kierunki rozwoju to RDP z kluczami owiniętymi SAES, provisioning przez ECDH i przeniesienie kluczy czujników do centrali. Dalsze to druga bramka, wdrożenie w GCP, przekaźnik (pole `ttl`), analiza wzorców ruchu rolet i rzeczywisty mechanizm linkowy.

#pagebreak()

#show bibliography: set heading(numbering: none)
#bibliography("bib.bib", style: "ieee")

#pagebreak()

// ── Załącznik ───────────────────────────────────────────────────────────────────────────────
#counter(heading).update(0)
#set heading(numbering: "A.1", supplement: [Załącznik])

= Wyniki pomiarów <zal:pomiary>
Program `gateway/measurements/rx.py` zapisuje `frames.csv` (czas, numer, RSSI, CRC każdej ramki) i `points.csv` (nadane, odebrane, błędy CRC, PER, średnie RSSI na punkt).

Komplet danych (surowe `points.csv` i `frames.csv` dla każdego przebiegu LOS, NLOS i zakłóceń, wraz z przebiegami odrzuconymi i powtórzonymi) znajduje się w katalogu `measurements/`, a przebieg pomiarów, powtórzenia i ich przyczyny opisuje dziennik `measurements/dziennik-pomiarow.md`. Szczegółowe tabele zadań 1–4 zawiera też osobne sprawozdanie `sprawozdanie/badanie-lacza.md`.
