# Badanie łącza radiowego – sprawozdanie

**Projekt:** Roller Guard – linkowy czujnik otwarcia rolet (BIRC 26Z, temat 3)
**Autor:** Wiktor Zawadzki
**Data pomiarów:** 15–16.12.2026
**Miejsce:** korytarz biurowy, długość 16 m, oraz trasa przez ściany i stropy (NLOS)

Sprawozdanie obejmuje zadania 1–4 z karty „BIRC Projekt – Badanie łącza radiowego”:

| Zadanie | Zakres |
|---|---|
| 1 | LOS: RSSI i poprawność odbioru w funkcji odległości; a) parametry modelu potęgowego; b) największa odległość z poprawnym odbiorem |
| 2 | NLOS: jak zadanie 1, z przeszkodami między antenami |
| 3 | zakłócenia sąsiedniokanałowe, nadajnik i odbiornik blisko: najmniejsza odległość zakłócacza od odbiornika dla ±1 i ±2 kanałów |
| 4 | jak zadanie 3, nadajnik i odbiornik daleko |

## 1. Stanowisko pomiarowe

Wszystkie radia pracują z parametrami systemu (`common/radio_params.h`).

| Parametr | Wartość |
|---|---|
| radio | SX1276 (RFM95W), FSK 50 kb/s, dewiacja ±25 kHz, pasmo odbiornika 50 kHz (jednostronnie), moc 14 dBm (PA_BOOST) |
| kanały | kanał 0 = 868,3 MHz; kanały co 100 kHz: ±1 = 868,2 / 868,4 MHz, ±2 = 868,1 / 868,5 MHz |
| pakiet | preambuła 5 B, słowo synchronizacji 3 B, bajt długości, 16 B danych, CRC-16, wybielanie |
| ramka pomiarowa | typ 0xB3, numer ramki, moc, kanał, numer serii, wypełnienie „BIRC-STAGE”; czas nadawania 4,32 ms |
| seria (punkt pomiarowy) | zad. 1–2: 100 ramek co 500 ms (50 s); zad. 3–4: 50 ramek co 500 ms (25 s) |
| odbiornik | Raspberry Pi + RFM95W, program `gateway/measurements/rx.py` |
| nadajnik, zad. 1–2 | NUCLEO-U545RE z nakładką PW (RFM95W), program `lab_meas`, zasilanie z powerbanku |
| sygnał użyteczny, zad. 3–4 | Raspberry Pi 4 + Grove LoRa Radio 868 MHz (RFM95 za mostkiem UART), `measurements/tx.py` |
| zakłócacz, zad. 3–4 | NUCLEO z `lab_meas`: ramki 60 B jedna za drugą (ok. 90 % czasu), 14 dBm, kanał ±1 albo ±2 |
| kontrola widma | HackRF Pro z anteną MikroTik LoRa 868 MHz, tylko odbiór |
| anteny | antena pręcikowa RFM95W (nadajnik i odbiornik), pionowo, ok. 1 m nad podłogą |

![Stanowisko LOS i NLOS](schematy/4.1-stanowisko-los-nlos.svg)

## 2. Metodyka

Każdy punkt pomiarowy to jedna seria ramek. Odbiornik zapisuje każdą ramkę (numer, RSSI, poprawność CRC) i podsumowanie punktu. Ramka z błędem CRC liczy się jako stracona. RSSI jest odczytywane z rejestru `RegRssiValue` w chwili wykrycia słowa synchronizacji (rozdzielczość 0,5 dB) i uśredniane w skali liniowej (mW).

$$\mathrm{PER} = \frac{N_\text{nadane} - N_\text{odebrane}}{N_\text{nadane}}$$

**Zadania 1–2.** Model potęgowy [1], parametry $P_r(d_0)$ i $n$ wyznaczone metodą najmniejszych kwadratów dla $d_0 = 1$ m:

$$P_r(d) = P_r(d_0) - 10\,n \log_{10}\frac{d}{d_0} + X_\sigma$$

- $P_{min}$ to najniższe średnie RSSI, przy którym PER ≤ 10 %, wyznaczone łącznie dla LOS i NLOS, bo jest to cecha odbiornika.
- Największa odległość z poprawnym odbiorem wynika z modelu:

$$d_{max} = d_0 \cdot 10^{\frac{P_r(d_0) - P_{min}}{10\,n}}$$

Dla porównania podano też największą zmierzoną odległość z PER ≤ 10 %.

**Zadania 3–4.** Sygnałem użytecznym jest moduł Grove (RFM95 na Raspberry Pi), zakłócaczem NUCLEO nadające ramki 60 B jedna za drugą (ok. 90 % czasu) na wybranym kanale sąsiednim. Przy stałej pozycji nadajnika użytecznego zmieniano odległość zakłócacza od odbiornika i mierzono PER. Kanał zakłócacza ustalano na stałe w firmware i potwierdzano odbiornikiem SDR (HackRF) przed każdą serią; przed serią odbiornik mierzy też RSSI na kanałach −2…+2, co daje moc zakłócenia.
- $d_{min}$ to najmniejsza odległość zakłócacza, od której wszystkie serie są odebrane bez straty.
- $C/I$ to RSSI sygnału użytecznego minus RSSI zakłócenia na jego kanale.
- „Blisko” (zadanie 3) to odległość nadajnik–odbiornik 1,5 m (sygnał ok. −23 dBm). „Daleko” (zadanie 4) uzyskano, zmniejszając moc modułu Grove do 2 dBm (sygnał −46 dBm, poziom odpowiadający odległości równoważnej ≈ 15 m w modelu NLOS), bo długość kabla nie pozwalała odsunąć modułu fizycznie dalej niż 2 m.

![Układ pomiaru zakłóceń](schematy/4.4-zaklocenia-uklad.svg)

## 3. Zadanie 1 – propagacja LOS

Trasa: prosty korytarz, 16 m, bez przeszkód między antenami. 100 ramek na punkt.

| $d$ [m] | Nadane | Odebrane | Błędy CRC | PER [%] | RSSI śr. [dBm] |
|---:|---:|---:|---:|---:|---:|
| 1 | 100 | 100 | 0 | 0 | −9,9 |
| 1,5 | 100 | 100 | 0 | 0 | −8,9 |
| 2 | 100 | 100 | 0 | 0 | −18,0 |
| 3 | 100 | 100 | 0 | 0 | −17,4 |
| 4 | 100 | 100 | 0 | 0 | −26,3 |
| 6 | 100 | 100 | 0 | 0 | −29,9 |
| 8 | 100 | 100 | 0 | 0 | −23,1 |
| 9 | 100 | 100 | 0 | 0 | −27,5 |
| 11 | 100 | 100 | 0 | 0 | −30,3 |
| 16 | 100 | 100 | 0 | 0 | −51,2 |

Na całej trasie PER = 0. Punkt 16 m powtórzono (−46,2 dBm, PER 1 %, jeden błąd CRC przy chwilowym zaniku do −81,5 dBm) — zgodny z pierwszym pomiarem.

![RSSI w funkcji odległości](wyniki/rssi-odleglosc.svg)

**a) Parametry modelu:** $P_r(d_0)$ = −6,9 dBm, $n$ = 2,69, $\sigma$ = 6,1 dB.

Wykładnik $n$ = 2,69 jest zbliżony do wartości dla wolnej przestrzeni ($n$ = 2) i mieści się w typowym zakresie 2–3 dla pomieszczeń [1]. RSSI mocno skacze między sąsiednimi punktami (np. na 8 m sygnał był silniejszy niż na 6 m), stąd duże $\sigma$. Powodem są odbicia od ścian, podłogi i sufitu korytarza: w jednych miejscach fale odbite wzmacniają sygnał, w innych go osłabiają. Duży wpływ na wynik ma ostatni punkt (16 m, −51 dBm): bez niego wychodzi $n$ = 2,01, czyli prawie jak w wolnej przestrzeni.

**b) Największa odległość:** próg czułości wyznaczono razem z NLOS (rozdz. 4): $P_{min}$ = −67,9 dBm. Z modelu LOS wychodzi $d_{max}$ ≈ 185 m. To jednak tylko wynik z modelu, daleko poza zmierzonym zakresem: korytarz ma 16 m i na całej jego długości odbiór był bezbłędny. W budynku nie ma dłuższej trasy bez przeszkód, więc w praktyce zasięg LOS ograniczają ściany.

## 4. Zadanie 2 – propagacja NLOS

Trasa: od bramki w głąb budynku, przez ściany i stropy. Odległość liczona w linii prostej.

| $d$ [m] | Przeszkoda | Nadane | Odebrane | Błędy CRC | PER [%] | RSSI śr. [dBm] |
|---:|---|---:|---:|---:|---:|---:|
| 1 | drzwi drewniane | 100 | 100 | 0 | 0 | −13,2 |
| 1,5 | drzwi drewniane | 100 | 100 | 0 | 0 | −14,6 |
| 2 | drzwi drewniane | 100 | 100 | 0 | 0 | −22,4 |
| 3 | drzwi drewniane | 100 | 100 | 0 | 0 | −28,0 |
| 4 | ściana gipsowo-kartonowa | 100 | 100 | 0 | 0 | −21,3 |
| 6 | ściana gipsowo-kartonowa | 100 | 100 | 0 | 0 | −25,6 |
| 8 | ściana żelbetowa | 100 | 100 | 0 | 0 | −32,7 |
| 9 | ściana żelbetowa | 100 | 100 | 0 | 0 | −39,9 |
| 11 | ściana gipsowo-kartonowa, ściana szklana | 100 | 100 | 0 | 0 | −44,8 |
| 16 | 2 ściany żelbetowe, ściana szklana | 100 | 100 | 0 | 0 | −52,1 |
| 20 | 2 ściany żelbetowe, ściana szklana | 100 | 100 | 0 | 0 | −53,2 |
| 25 | 2 ściany żelbetowe, ściana szklana | 100 | 100 | 0 | 0 | −54,4 |
| 28 | ściana żelbetowa, ściana gipsowo-kartonowa | 100 | 100 | 0 | 0 | −46,5 |
| 38 | 2 ściany żelbetowe, 3 ściany gipsowo-kartonowe | 100 | 99 | 0 | 1 | −67,9 |
| 45 | 2 ściany żelbetowe, 2 ściany gipsowo-kartonowe | 100 | 100 | 0 | 0 | −54,1 |
| 60 | strop, ściany żelbetowe | 100 | 0 | – | 100 | – (brak odbioru) |
| 80 | strop, ściany żelbetowe | 100 | 0 | – | 100 | – (brak odbioru) |

**a) Parametry modelu** (punkty z odbiorem, 1–45 m): $P_r(d_0)$ = −10,1 dBm, $n$ = 3,04, $\sigma$ = 5,7 dB.

**b) Największa odległość:** próg czułości $P_{min}$ = −67,9 dBm (najniższe średnie RSSI z PER ≤ 10 %, punkt 38 m). Z modelu NLOS $d_{max}$ ≈ 80 m. Zmierzono: poprawny odbiór do 45 m, brak odbioru na 60 i 80 m, więc rzeczywista granica leży między 45 a 60 m.

Względem LOS wykładnik rośnie z 2,69 do 3,04, a sygnał na tej samej odległości jest słabszy (na 11 m: −44,8 dBm NLOS wobec −30,3 dBm LOS, czyli ok. 14 dB tłumienia ścian). Skoki RSSI wynikają głównie z różnej liczby i rodzaju przeszkód na kolejnych pozycjach. Na 28 m sygnał był silniejszy niż na 20–25 m, bo po drodze była jedna ściana żelbetowa zamiast dwóch. Podobnie na 45 m sygnał był silniejszy niż na 38 m, bo trasa przechodziła przez jedną ścianę gipsowo-kartonową mniej. Na 60 i 80 m sygnał przechodził dodatkowo przez strop i nie dotarła żadna ramka.

## 5. Zadanie 3 – zakłócenia sąsiedniokanałowe, nadajnik i odbiornik blisko

Odległość nadajnik–odbiornik: 1,5 m, RSSI sygnału użytecznego (moduł Grove, 14 dBm): ok. −23 dBm. Zakłócacz (NUCLEO, 14 dBm, ramki 60 B jedna za drugą) zbliżano do odbiornika, 50 ramek na punkt.

| Odstęp | $f_\text{zakł}$ [MHz] | $d_\text{zakł}$ [m] | Nadane | Odebrane | PER [%] | RSSI zakł. [dBm] |
|---|---:|---:|---:|---:|---:|---:|
| +2 | 868,5 | 4 | 50 | 1 | 98 | −25,1 |
| +2 | 868,5 | 8 | 50 | 3 | 94 | −32,6 |
| +2 | 868,5 | 12 | 50 | 0 | 100 | −37,1 |
| +2 | 868,5 | 16 | 50 | 1 | 98 | −52,1 |
| −2 | 868,1 | 4 | 50 | 0 | 100 | −29,3 |
| −2 | 868,1 | 16 | 50 | 1 | 98 | −40,2 |
| −1 | 868,2 | 4 | 50 | 18 | 64 | −21,2 |
| −1 | 868,2 | 16 | 50 | 28 | 44 | −34,7 |
| +1 | 868,4 | 4 | 50 | 29 | 42 | −25,9 |
| +1 | 868,4 | 16 | 50 | 32 | 36 | −44,9 |

Odbiór był zakłócany na **całej długości korytarza** (4–16 m), niezależnie od odległości zakłócacza. Nawet na 16 m, gdzie sygnał użyteczny był ok. 29 dB silniejszy od zakłócenia (kanał +2: sygnał −23 dBm, zakłócenie −52 dBm), prawie wszystkie ramki przepadły. Wyjaśnienie: zakłócacz nadaje ramki w **tym samym formacie co system** (ta sama preambuła, słowo synchronizacji i CRC), więc odbiornik bierze je za własne, odbiera je i w tym czasie gubi ramki od nadajnika. Sprawdzono to osobno: bramka ustawiona na kanał 0, przy wyłączonym nadajniku użytecznym, w 7 s odebrała 92 poprawne ramki zakłócacza nadawane na kanale +2.

| Odstęp | $d_{min}$ [m] | Uwaga |
|---|---:|---|
| ±1 kanał | > 16 | odbiór częściowo zakłócony (PER 36–64 %) na całej trasie |
| ±2 kanały | > 16 | odbiór zakłócony niemal całkowicie (PER 94–100 %) na całej trasie |

Najmniejsza odległość zakłócacza jest więc dla obu odstępów większa niż długość korytarza (16 m). W tabeli kanał ±2 przeszkadza bardziej niż ±1, choć spodziewano się odwrotnie. Kanały ±1 zmierzono jednak kilka godzin później niż ±2, bo przycisk zmiany kanału w nadajniku działał wadliwie i trzeba było przeprogramować nadajnik. Jak pokazało zadanie 4, wieczorem zakłócacz działał coraz słabiej. Po południu kanał −1 na 4 m też dawał PER 100 % (0/50 ramek), więc różnica między ±1 a ±2 wynika raczej z pory pomiaru niż z odstępu kanałów.

## 6. Zadanie 4 – zakłócenia sąsiedniokanałowe, nadajnik i odbiornik daleko

Odległość nadajnik–odbiornik fizycznie 2 m (ograniczenie długości kabla modułu); słaby sygnał „jak z daleka” uzyskano, zmniejszając moc modułu Grove do 2 dBm (minimum). Poziom sygnału użytecznego: −46 dBm, co w modelu NLOS (rozdz. 4) odpowiada **odległości równoważnej ≈ 15 m**. Punkt odniesienia bez zakłóceń: 20/20 ramek, PER = 0.

| Odstęp | $f_\text{zakł}$ [MHz] | $d_\text{zakł}$ [m] | Nadane | Odebrane | PER [%] | RSSI zakł. [dBm] |
|---|---:|---:|---:|---:|---:|---:|
| +2 | 868,5 | 4 | 50 | 50 | 0 | −25,4 |
| +2 | 868,5 | 16 | 50 | 50 | 0 | −46,6 |

Tym razem zakłócacz **nie zakłócił** odbioru (PER 0), mimo słabego sygnału użytecznego i silnego zakłócenia. Dla kontroli w tym samym miejscu powtórzono pomiar przy pełnej mocy modułu Grove (14 dBm) i też wyszło PER 0. Po południu w takim samym układzie (kanał +2, zakłócacz 4 m, Grove 14 dBm) PER wynosił 98 %. Bramka widziała silny sygnał zakłócacza na jego kanale, ale tym razem nie odebrała żadnej jego ramki (0 w 7 s, po południu 92).

Skuteczność zakłócacza zmieniała się więc w ciągu dnia:
- po południu (ok. 17:40–18:00): zakłócanie prawie pełne, PER 94–100 %;
- wczesnym wieczorem (ok. 21:20): zakłócanie częściowe, PER 36–64 %;
- później (od ok. 21:40): brak zakłóceń, PER 0.

Nie udało się ustalić dokładnej przyczyny. Między sesjami bramka była restartowana po zaniku zasilania, a nadajnik kilka razy przeprogramowany, co mogło mieć wpływ. Z tego powodu dla zadania 4 nie udało się wyznaczyć powtarzalnej odległości $d_{min}$. Wynikiem jest obserwacja, że przy tym samym ustawieniu zakłócacz raz blokuje odbiór prawie całkowicie, a raz wcale.

## 7. Wnioski

- **Propagacja.** Model potęgowy dobrze pasuje do pomiarów. W korytarzu (LOS) wyszło $n$ = 2,69, czyli niewiele więcej niż w wolnej przestrzeni, a przez ściany (NLOS) $n$ = 3,04. Ściany wyraźnie osłabiają sygnał: na 11 m różnica między LOS a NLOS to ok. 14 dB.
- **Zasięg.** Przez ściany i stropy odbiór działał bez błędów do 45 m, a na 60 m już nie. Najsłabszy poprawnie odebrany sygnał miał −67,9 dBm. Taki zasięg z zapasem wystarcza na dom lub mieszkanie, więc jedna bramka obsłuży wszystkie czujniki.
- **Zakłócenia.** Zakłócacz na sąsiednim kanale blokował odbiór na całej długości korytarza, nawet gdy był dużo słabszy od sygnału użytecznego. Powodem jest to, że nadawał ramki w tym samym formacie co system, więc odbiornik brał je za swoje. Liczy się więc nie tylko moc zakłócenia, ale też to, czy odbiornik „rozpoznaje” jego ramki.
- **Zmienność wyników.** Ten sam zakłócacz w tym samym miejscu po południu blokował odbiór prawie całkowicie, a wieczorem wcale. Dlatego nie udało się wyznaczyć powtarzalnej minimalnej odległości zakłócacza w zadaniu 4, a porównanie ±1 i ±2 w zadaniu 3 jest niepewne, bo kanały mierzono o różnych porach. Pomiary zakłóceń warto powtórzyć w jednej sesji, wszystkie kanały po kolei.
- **Wnioski dla systemu Roller Guard.** Skoro odbiornik przyjmuje każdą ramkę w poprawnym formacie, sama warstwa radiowa nie chroni systemu. Dlatego w systemie są: szyfrowanie i uwierzytelnianie ramek (AES-CCM), dzięki którym fałszywa ramka zostanie odrzucona (samego zagłuszania to jednak nie powstrzyma), przeskakiwanie między 5 kanałami oraz alarm przy utracie łączności z czujnikiem, który może oznaczać zagłuszanie.

## Bibliografia

1. T. S. Rappaport, *Wireless Communications: Principles and Practice*, wyd. 2, Prentice Hall, 2002.
2. Semtech, *SX1276/77/78/79 – 137 MHz to 1020 MHz Low Power Long Range Transceiver*, karta katalogowa.
3. ETSI EN 300 220-2, *Short Range Devices (SRD) operating in the frequency range 25 MHz to 1 000 MHz*.
