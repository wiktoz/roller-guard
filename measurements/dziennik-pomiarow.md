# Dziennik pomiarów łącza radiowego (etap 3)

Przebieg pomiarów, powtórzenia i ich przyczyny. Materiał do sprawozdania `sprawozdanie/badanie-lacza.md` i rozdziału „Badanie łącza radiowego” w sprawozdaniu głównym.

## 15.12.2026, korytarz biurowy (16 m)

**Stanowisko**
- baza: router MikroTik, bramka (czarna RPi + RFM95W) i laptop na kablu;
- nadajnik: NUCLEO-U545RE z `lab_meas` na powerbanku;
- kontrola widma: HackRF Pro + antena MikroTik LoRa 868 MHz, tylko odbiór.

**Zegar bramki:** RPi nie ma internetu ani zegara RTC i spóźnia się o **9 h 54 min 40 s** (12:07:11 na laptopie = 02:12:31 na RPi). Znaczniki czasu w `points.csv` i `frames.csv` są w czasie RPi; rzeczywisty czas = czas RPi + 9:54:40.

### Podsłuch systemu (przed zadaniami 1–2)

Nucleo z `roller_node`, usługa bramki włączona, nagranie URH 21 s (868,0 MHz, 2 MS/s). Narzędzie `gateway/measurements/sniff.py` rozkodowało 8 z 8 ramek z poprawnym CRC. Wynik: `measurements/podsluch/system-roller-node.txt`.
- Jawne: nagłówek (wersja, klasa, `net_id`, adresy, `fcnt`, `sid`, `ttl`).
- Niejawne: 24 B szyfrogramu i 8 B MIC, inne w każdej ramce.

### Zadanie 1, przebieg 1: odrzucony (`measurements/LOS_ciagla_nosna/`)

Czas: 11:39–11:48 (01:44–01:53 czasu RPi). Punkty: 1; 1,5; 2; 3; 4; 6; 8; 11; 16 m.

| d [m] | odebrane / 100 | PER [%] | RSSI śr. [dBm] | RSSI min…max [dBm] |
|---:|---:|---:|---:|---|
| 1 | 100 | 0 | −5,1 | −7,0…−3,5 |
| 1,5 | 99 | 1 | −15,9 | −22,0…−12,0 |
| 2 | 98 | 2 | −10,4 | −13,0…−8,0 |
| 3 | 96 | 4 | −16,2 | −19,0…−11,0 |
| 4 | 94 | 6 | −17,2 | −40,5…−15,5 |
| 6 | 96 | 4 | −35,6 | −55,5…−24,0 |
| 8 | 96 | 4 | −25,3 | −33,0…−23,0 |
| 11 | 96 | 4 | −24,4 | −35,0…−22,5 |
| 16 | 98 | 2 | −29,5 | −32,5…−27,5 |

**Objaw.** Ramki ginęły pojedynczo i losowo (1–6 %), także przy RSSI −10…−17 dBm, gdzie odbiór powinien być bezbłędny. Strata nie rosła z odległością.

**Diagnoza.**
1. Po serii bramka mierzyła RSSI przy bezczynnym nadajniku: na 868,3 MHz był ciągły sygnał (mediana −9,5 dBm przez 60 s, ponad 70 tys. wykryć preambuły).
2. Skan kanałów pokazał ten sygnał na samym kanale 0:

   | kanał | −2 | −1 | 0 | +1 | +2 |
   |---|---:|---:|---:|---:|---:|
   | RSSI [dBm] | −38 | −9,6 | −8,5 | −9,6 | −43 |

3. Po odłączeniu Nucleo od zasilania sygnał zniknął.

**Przyczyna.**
- W `lab_meas` obsługa końca nadawania (`on_tx_done`) tylko ustawiała flagę.
- Sterownik radia w trybie FSK po PacketSent zmienia jedynie stan programowy (`RF_IDLE`), a nie tryb układu.
- SX1276 zostawał więc w trybie TX i nadawał nośną między ramkami i po zakończeniu serii.

**Skutki dla danych.**
- RSSI jest wiarygodne: mierzone na ramce, a nośna pochodziła z tego samego nadajnika z tą samą mocą. Kontrola: 1 m w przebiegu 1 dał −5,1 dBm, a po poprawce −4,8 dBm.
- PER jest zawyżony. Nośna na kanale odbioru wyzwalała wykrycie preambuły bez słowa synchronizacji, a strażnik restartował wtedy odbiornik; ramka, która trafiła na restart, ginęła.
- Ciągła emisja łamała limit 1 % czasu nadawania w podpaśmie 868,0–868,6 MHz.

**Poprawka.** Funkcja `on_tx_done()` w `node/firmware/apps/lab_meas.c` wywołuje teraz `Radio.Standby()`. Weryfikacja:
- tło przy bezczynnym Nucleo 1 m od bramki: −87 dBm na wszystkich kanałach;
- seria testowa na 1 m: 100/100 ramek, PER 0 %, RSSI −4,8 dBm.

Przebieg 1 zostaje w archiwum: dokumentuje błąd i powtarzalność RSSI. Nie wchodzi do modelu ani do P_min.

### Zadanie 1, przebieg 2: przerwany (`measurements/LOS_przerwany_1/`)

Start ok. 12:10. Przerwany na życzenie wykonującego po pierwszym punkcie (1 m: 100/100, PER 0 %). Nie wchodzi do analizy.

### Zadanie 1, przebieg 3: przerwany (`measurements/LOS_przerwany_2/`)

Start ok. 12:15. Plan: 1; 1,5; 2; 3; 4; 6; 8; 9; 11; 16 m (dodany punkt 9 m).

Zmierzone 3 punkty, każdy 100/100 (PER 0 %): 1 m −3,4 dBm, 1,5 m −6,4 dBm, 2 m −15,1 dBm.
- Ok. 13:10 Nucleo został zresetowany. Licznik serii zaczął się od 1, więc odbiornik odrzucał kolejne serie jako spoza planu.
- O 13:47 odbiornik zatrzymano; pusty punkt nie został zapisany.
- Potem na Nucleo wgrano `lab_hello` na demo podsłuchu, a następnie z powrotem `lab_meas`.

Przebieg nie wchodzi do analizy. Pomiar powtórzono w całości od 1 m, żeby wszystkie punkty pochodziły z jednej sesji i jednego ustawienia stanowiska.

### Zadanie 1, przebieg 4: ważny (`measurements/LOS/`)

Start 15:42 (05:47 czasu RPi). Nucleo zresetowany tuż przed startem. Serie od 15:44 do 16:05.

| d [m] | odebrane / 100 | PER [%] | RSSI śr. [dBm] | RSSI min…max [dBm] |
|---:|---:|---:|---:|---|
| 1 | 100 | 0 | −9,9 | −13,0…−7,0 |
| 1,5 | 100 | 0 | −8,9 | −12,5…−6,5 |
| 2 | 100 | 0 | −18,0 | −27,0…−13,0 |
| 3 | 100 | 0 | −17,4 | −29,5…−14,5 |
| 4 | 100 | 0 | −26,3 | −45,5…−23,0 |
| 6 | 100 | 0 | −29,9 | −42,5…−26,0 |
| 8 | 100 | 0 | −23,1 | −34,5…−19,0 |
| 9 | 100 | 0 | −27,5 | −34,5…−26,0 |
| 11 | 100 | 0 | −30,3 | −40,0…−29,0 |
| 16 | 100 | 0 | −51,2 | −71,0…−44,5 |

**Model** (`analyze.py`, d0 = 1 m): P_r(d0) = −6,9 dBm, n = 2,69, σ = 6,1 dB. Bez punktu 16 m: −9,6 dBm, n = 2,01, σ = 3,7 dB.
- Żaden punkt nie miał PER > 10 %, więc P_min = −51,2 dBm jest tylko górnym ograniczeniem. Wynikające z niego d_max = 44 m to ograniczenie dolne; ustalimy je po NLOS.
- 16 m: RSSI przez większość serii −50…−57 dBm, pod koniec −45 dBm, pojedyncze spadki do −71 dBm. To 22 dB mniej niż w przebiegu 1 na 16 m (−29,5 dBm). Powtórzenie (niżej) dało podobny wynik, więc to nie przypadkowe zasłonięcie, tylko cecha tego miejsca. Opis otoczenia punktu: *(do uzupełnienia przez wykonującego)*.
- 1 m: −9,9 dBm wobec −5,1 dBm (przebieg 1) i −3,4 dBm (przebieg 3). Rozrzut ok. 6 dB w tej samej odległości między sesjami (ustawienie anteny, ręka, dokładne miejsce).

**Awaria zasilania bramki ok. 16:05, kilka sekund po punkcie 16 m.**
- Ostatni zapis nie trafił z pamięci podręcznej na kartę. Wiersz 16 m w `points.csv` (77 B) i jego 100 ramek w `frames.csv` zamieniły się w bajty zerowe. Pozostałe 9 punktów jest całych.
- `rx.log` był kompletny: 100 ramek serii 10 z numerami 0–99 i RSSI każdej oraz podsumowanie odbiornika.
- Z logu odtworzono ramki i wiersz punktu. Średnia −51,24 dBm zgadza się z podsumowaniem wypisanym przez odbiornik. Wiersz ma notatkę „odtworzony z rx.log”, a uszkodzone pliki zostały jako `*.uszkodzony`.
- Poprawka: `append_csv()` w `rx.py` wywołuje teraz `fsync` po każdym punkcie.
- Po restarcie zegar RPi cofnął się (czas odtworzony z ostatniego zapisu): **przesunięcie 9 h 58 min 27 s** (16:06:40 na laptopie = 06:08:13 na RPi). Usługa `roller-guard-gateway` uruchomiła się sama; przed kolejnym pomiarem trzeba ją zatrzymać.

### Zadanie 1, powtórzenie punktu 16 m (`measurements/LOS_powt_16/`)

Ok. 16:15 (06:17 czasu RPi), ten sam Nucleo bez resetu (seria 11), to samo miejsce. Powód: punkt 16 m z przebiegu 4 odstawał od modelu o ok. 12 dB.

| d [m] | odebrane / 100 | błędy CRC | PER [%] | RSSI śr. [dBm] | RSSI min…max [dBm] |
|---:|---:|---:|---:|---:|---|
| 16 | 99 | 1 | 1 | −46,2 | −81,5…−41,0 |

- Wynik bliski pierwszemu (−51,2 dBm), więc punkt zostaje w modelu bez zmian.
- Pierwsza strata ramki w LOS: błąd CRC w chwilowym zaniku do −81,5 dBm. Na wykresie powtórzenie jest pokazane trójkątem; do modelu nie wchodzi.
- Model z obiema seriami 16 m: P_r(d0) = −6,2 dBm, n = 2,89, σ = 6,1 dB.

## 16.12.2026, to samo miejsce

**Zegar bramki** po ponownym uruchomieniu: 16:16:18 (16.12) na laptopie = 06:34:52 (15.12) na RPi, czyli RPi spóźnia się o **33 h 41 min 26 s**. Czas w plikach z tego dnia: czas RPi + 33:41:26.

**Nadajnik:** na Nucleo ponownie wgrano `lab_meas` (16:17); licznik serii od 1.

### Zadanie 2, NLOS (`measurements/NLOS/`)

Start ok. 16:24, te same odległości co w LOS plus 20 i 25 m. Przeszkody: *(do uzupełnienia przez wykonującego)*.

| d [m] | odebrane / 100 | PER [%] | RSSI śr. [dBm] | RSSI min…max [dBm] |
|---:|---:|---:|---:|---|
| 1 | 100 | 0 | −13,2 | −15,5…−11,5 |
| 1,5 | 100 | 0 | −14,6 | −17,0…−12,5 |
| 2 | 100 | 0 | −22,4 | −25,5…−20,5 |
| 3 | 100 | 0 | −28,0 | −53,0…−23,0 |
| 4 | 100 | 0 | −21,3 | −23,0…−20,0 |
| 6 | 100 | 0 | −25,6 | −27,5…−23,5 |
| 8 | 100 | 0 | −32,7 | −54,0…−29,5 |
| 9 | 100 | 0 | −39,9 | −47,5…−33,5 |
| 11 | 100 | 0 | −44,8 | −47,5…−41,5 |
| 16 | 100 | 0 | −52,1 | −61,5…−47,0 |
| 20 | 100 | 0 | −53,2 | −56,5…−52,0 |
| 25 | 100 | 0 | −54,4 | −63,0…−52,5 |

**20 i 25 m.**
- Ok. 45 s po punkcie 16 m licznik serii Nucleo zaczął się od 1 (reset albo chwilowy brak zasilania z powerbanku). Plan odrzucił obie kolejne serie jako spoza planu.
- `rx.log` zawierał obie serie w całości (po 100/100 ramek, bez błędów CRC). Wykonujący potwierdził, że seria 1 była na 20 m, a seria 2 na 25 m. Punkty dopisano z logu z notatką „odtworzony z rx.log”.
- Poprawka: `rx.py --plan` rozpoznaje reset nadajnika (numer serii mniejszy od poprzedniego) i przypisuje nową serię do kolejnego punktu planu (test `test_plan_continues_after_a_transmitter_reset`).

**Model z punktów 1–16 m:** P_r(d0) = −10,3 dBm, n = 2,98, σ = 5,1 dB. Strat nie było nigdzie, więc próg czułości nie wynika z tych punktów.

### Zadanie 2, dalsze miejsca na innych piętrach (`measurements/NLOS_daleko/`)

Cel: znaleźć miejsca, w których PER przekracza 10 %, żeby wyznaczyć zasięg i próg czułości. Plan: 30, 45, 60 m; start ok. 16:55. Wykonujący zmierzył jednak 28, 38, 60 i 80 m (odległość w linii prostej od bramki). Miejsca i przeszkody: *(do uzupełnienia przez wykonującego)*.

| d [m] | seria | odebrane / 100 | PER [%] | RSSI śr. [dBm] | RSSI min…max [dBm] |
|---:|---:|---:|---:|---:|---|
| 28 | 3 | 100 | 0 | −46,5 | −50,0…−45,0 |
| 38 | 4 | 99 | 1 | −67,9 | −72,5…−61,0 |
| 60 | 5 | 0 | 100 | – | – |
| 80 | 6 | 0 | 100 | – | – |
| 45 | 7 | 100 | 0 | −54,1 | −56,0…−53,5 |

- Plan przypisał serie 3 i 4 do 30 i 45 m. Odległości poprawiono na podane przez wykonującego (28 i 38 m). Pliki z planu zostały jako `*.plan-30-45-60`.
- Z serii 5 i 6 (60 i 80 m) nie dotarła ani jedna ramka, więc plan ich nie zapisał. Dopisano je jako PER 100 % z notatką.
- Punkt 45 m dołożony ok. 17:25 osobnym planem (seria 7). Sygnał silniejszy niż na 38 m, czyli w innym miejscu było mniej przeszkód.

**Wynik zadań 1b i 2b** (`analyze.py`, NLOS = `NLOS` + `NLOS_daleko`):
- P_min = −67,9 dBm: najniższe średnie RSSI przy PER ≤ 10 % (NLOS, 38 m). Między 38 m (PER 1 %) a 60 m (PER 100 %) nie ma punktu pośredniego, więc rzeczywista czułość jest równa P_min albo lepsza.
- NLOS (1–45 m): P_r(d0) = −10,1 dBm, n = 3,04, σ = 5,7 dB. Z modelu d_max = 80 m; zmierzone: odbiór na 45 m (PER 0 %), brak na 60 i 80 m.
- LOS (1–16 m): P_r(d0) = −6,9 dBm, n = 2,69, σ = 6,1 dB. Z modelu d_max = 185 m (ekstrapolacja daleko poza zmierzone 16 m).

### Zadanie 3, próba (`measurements/J_blisko_proba/`): odrzucona

Ok. 17:35, punkt 8 m z etykietą `J+1`: 0/50 ramek Grove. Pomiar mocy przed serią: szum (ok. −87 dBm) na wszystkich kanałach, czyli zakłócacz nie nadawał w chwili pomiaru (zła kolejność: zakłócacz trzeba włączyć przed komendą).

Kontrola z zakłócaczem włączonym, Nucleo ok. 2 m od bramki:
- HackRF: wszystkie ramki zakłócacza na 868,5 MHz (kanał +2, a nie +1; wcześniej wciśnięto B3);
- RSSI na bramce: −2: −84,1, −1: −78,3, 0: −66,3, +1: −28,7, +2: −24,7 dBm;
- odbiornik nastrojony na kanał 0 dekodował przy tej mocy ramki zakłócacza z kanału +2 (60 B, poprawne CRC).

Punkt odrzucony. Pomiar zad. 3 od nowa, z kanałem zakłócacza sprawdzanym przed serią.

Druga próba ok. 17:40 (`measurements/J_blisko_proba2/`): `J+2`, 8 m, 2/50 ramek Grove (RSSI −27,5 dBm, odebrane tylko ramki 37 i 39). Pomiar mocy przed serią znowu pokazał szum: zakłócacz włączono po skanie. PER jest prawdziwy, ale bez mocy zakłócacza nie da się policzyć C/I, więc punkt powtórzono.

Poprawka: `stage3.sh jam` przekazuje kanał zakłócacza (`--jam-channel`), a `rx.py` przerywa punkt bez zapisu, jeśli przed serią RSSI na tym kanale jest poniżej −80 dBm. Grove wtedy nie nadaje.

### Zadanie 3, pomiar właściwy (`measurements/J_blisko/`)

Sygnał użyteczny: złota RPi + Grove, 1,5 m od bramki, 14 dBm. Zakłócacz: Nucleo (`lab_meas`, B2), ramki 60 B jedna za drugą, kanał +2 (868,5 MHz), 14 dBm. Seria: 50 ramek Grove.

| czas | d_zakł [m] | odebrane / 50 | PER [%] | RSSI sygnału [dBm] | RSSI zakł. na +2 [dBm] | C/I [dB] | uwagi |
|---|---:|---:|---:|---:|---:|---:|---|
| 07:36 | 8 | 0 | 100 | – | −86,7 | – | odrzucony: zakłócacz nie nadawał podczas skanu |
| 07:40 | 8 | 1 | 98 | −28,0 | −33,9 | (+5,9) | moc zakłócacza niepewna: skan trafił w moment włączania (kanały 0 i −2 też podniesione, kształt niezgodny z nadawaniem na +2) |
| 07:42 | 4 | 1 | 98 | −30,0 | −25,1 | −4,9 | ważny; skan pokazuje prawidłowe zbocze widma: +1 −30,1, 0 −67,2 dBm |
| 07:47 | 8 | 3 | 94 | −23,0 | −32,6 | +9,6 | ważny |
| 07:48 | 12 | 0 | 100 | – | −37,1 | – | ważny; brak odbioru, więc bez RSSI sygnału |
| 07:49 | 16 | 1 | 98 | −23,0 | −52,1 | +29,1 | ważny; koniec korytarza |

**Kanał ±1 (17:57 i 17:58), etykieta `J+1`.** Skan przed serią nie potwierdza kanału +1:

| czas | d [m] | odebrane / 50 | PER [%] | skan −2 / −1 / 0 / +1 / +2 [dBm] | wniosek |
|---|---:|---:|---:|---|---|
| 07:57 | 4 | 0 | 100 | −30,2 / **−29,5** / −66,2 / −79,4 / −83,7 | zakłócacz na **−1**, nie +1: zbocze opada w obie strony od −1 |
| 07:58 | 16 | 1 | 98 | −44,0 / −59,2 / −84,7 / −52,8 / −87,1 | kanał niejednoznaczny, skan niespójny (AGC/AFC) |

Punkt z 17:57 jest ważny jako pomiar dla **kanału −1** (zad. 3a obejmuje ±1). Punkt z 17:58 wymaga powtórzenia z kanałem sprawdzonym przed serią odbiornikiem HackRF, bo skan bramki przy silnym zakłóceniu bywa niewiarygodny. Etykiet w `points.csv` nie zmieniano; korektę trzeba wprowadzić przy analizie.

**Kanał −2 (18:03 i 18:04), etykieta `J-2`, potwierdzony HackRF-em przed serią.**

| czas | d [m] | odebrane / 50 | PER [%] | skan −2 / −1 / 0 / +1 / +2 [dBm] |
|---|---:|---:|---:|---|
| 18:03 | 4 | 0 | 100 | **−29,3** / −36,1 / −68,8 / −80,7 / −85,3 |
| 18:04 | 16 | 1 | 98 | **−40,2** / −42,5 / −82,1 / −79,8 / −86,9 |

Oba ważne; skan pokazuje zakłócacz na −2 ze zboczem opadającym w stronę 0.

**Przycisk B3 łapie podwójnie.** Każde naciśnięcie przeskakuje o dwa pozycje w cyklu kanałów (+1, +2, −1, −2), więc da się wejść tylko na parzyste kanały (+2 i −2); +1 i −1 są nieosiągalne przez B3. Weryfikacja kanału HackRF-em przed każdą serią (`sniff.py`) stała się konieczna, bo skan bramki przy silnym zakłóceniu bywa niewiarygodny. Reset Nucleo ustawia jam_idx = 0, czyli kanał +1 — to jedyny pewny sposób wejścia na +1.

**Stan zadania 3 (kanały z potwierdzonych skanów/HackRF, nie z etykiet):**
- **+2** (868,5 MHz): 4, 8, 12, 16 m — komplet, PER 94–100 %.
- **−2** (868,1 MHz): 4, 16 m — PER 98–100 %.
- **−1** (868,2 MHz): 4 m (wiersz 17:57) — PER 100 %.
- **+1** (868,4 MHz): brak czystego punktu. Do dokończenia: reset Nucleo → B2 → potwierdzić HackRF-em → `jam J+1 4` i `jam J+1 16`.

Do odrzucenia przy analizie: wiersze 07:36 (brak zakłócacza), 07:40 (moc niepewna), 07:58 (kanał niejednoznaczny). Etykiety `J+1` przy wierszach 17:57 i 17:58 są błędne (faktyczny kanał −1 i niejednoznaczny).

**Kanał +1 (16.12, 21:20 i 21:21), potwierdzony HackRF-em, firmware ze stałym kanałem.**

Z powodu podwójnego łapania B3 wgrano `lab_meas` zbudowany z `-DJAM_CHANNEL=1` (kanał +1 na stałe, B3 nieaktywny; CMake: `cmake --preset Debug -DJAM_CHANNEL=1`). HackRF przed serią: zakłócacz na +1 (868,4 MHz), 20/20 ramek.

| czas | d [m] | odebrane / 50 | PER [%] | RSSI sygnału [dBm] | skan −2 / −1 / 0 / +1 / +2 [dBm] |
|---|---:|---:|---:|---:|---|
| 21:20 | 4 | 29 | 42 | −25,0 | −80,1 / −66,2 / −27,4 / **−25,9** / −28,5 |
| 21:21 | 16 | 32 | 36 | −25,8 | −89,1 / −79,5 / −51,4 / **−44,9** / −42,7 |

**Zaskakujące: na +1 odbiór jest znacznie lepszy niż na +2** (PER 36–42 % wobec 94–100 %), mimo że +1 jest bliżej (100 kHz zamiast 200 kHz). Wynik powtarzalny na obu odległościach. Prawdopodobne wyjaśnienie: na +1 (100 kHz) ramki zakłócacza wpadają na tyle blisko środka pasma, że zaburzają AGC/AFC i preambułę, ale odbiornik nie synchronizuje się z nimi czysto, więc między zakłóceniami łapie część ramek Grove. Na +2 (200 kHz, poza pasmem AFC ±83 kHz) ramki zakłócacza są dekodowane jako czyste, poprawne pakiety (CRC OK) i odbiornik jest nimi zajęty prawie cały czas. Innymi słowy: najgroźniejsze jest zakłócenie, które odbiornik potrafi odebrać jako własną, poprawną ramkę, a nie to najbliższe.

**Kanał −1 (16.12, 21:26 i 21:27), firmware `-DJAM_CHANNEL=-1`, skan potwierdza −1.**

| czas | d [m] | odebrane / 50 | PER [%] | RSSI sygnału [dBm] | skan −2 / −1 / 0 / +1 / +2 [dBm] |
|---|---:|---:|---:|---:|---|
| 21:26 | 4 | 18 | 64 | −23,4 | −25,8 / **−21,2** / −22,8 / −56,4 / −55,2 |
| 21:27 | 16 | 28 | 44 | −23,9 | −36,0 / **−34,7** / −40,8 / −76,2 / −86,5 |

**Zbiorcze wyniki zadania 3** (sygnał Grove 1,5 m od bramki, zakłócacz 14 dBm, 50 ramek/punkt):

| kanał [MHz] | 4 m | 8 m | 12 m | 16 m |
|---|---|---|---|---|
| −2 (868,1) | PER 100 % | — | — | PER 98 % |
| −1 (868,2) | PER 64 % | — | — | PER 44 % |
| +1 (868,4) | PER 42 % | — | — | PER 36 % |
| +2 (868,5) | PER 98 % | PER 94 % | PER 100 % | PER 98 % |

**Wniosek zad. 3.** Przy odległości nadajnik–odbiornik 1,5 m zakłócacz blokuje odbiór niezależnie od odległości na całej długości korytarza (16 m), więc minimalna odległość zakłócacza (zad. 3a dla ±1 i zad. 3b dla ±2) jest **większa niż 16 m** i nie daje się zmierzyć w tym pomieszczeniu. Odstępy ±2 (PER 94–100 %) zakłócają silniej niż ±1 (PER 36–64 %), bo odbiornik dekoduje ramki z kanałów ±2 jako własne, poprawne pakiety (ta sama preambuła i słowo synchronizacji) i jest nimi zajęty; na ±1 ramki zakłócacza wpadają bliżej środka pasma, psują AGC/AFC, ale nie są dekodowane czysto, więc część ramek Grove przechodzi.

**Obserwacje.**
- **Odbiór jest zablokowany na całej dostępnej długości korytarza: 4, 8, 12 i 16 m dają PER 94–100 %.** Minimalna odległość zakłócacza z zad. 3b (kanał +2) jest więc **większa niż 16 m** i nie da się jej zmierzyć w tym korytarzu.
- PER nie maleje z odległością, mimo że moc zakłócenia spada zgodnie z modelem potęgowym: −25,1 dBm (4 m), −32,6 (8 m), −37,1 (12 m), −52,1 (16 m). Przy 16 m sygnał użyteczny jest **29 dB silniejszy** od zakłócenia, a odbiór i tak nie działa. To nie jest więc kwestia stosunku mocy, tylko zajmowania odbiornika przez ramki zakłócacza.
**Dowód zajęcia odbiornika (17:53, zakłócacz na +2, 16 m od bramki).** Bramka nastrojona na kanał 0 (868,3 MHz), bez nadawania Grove, podgląd `rx.py --listen --scan` przez ok. 7 s:
- RSSI kanałów: −2: −86,9, −1: −87,3, **0: −61,5, +1: −58,8, +2: −54,5 dBm** (zbocze widma zakłócacza);
- **153 ramki obce, w tym 92 pełne ramki 60 B zakłócacza, 0 błędów CRC**, RSSI ok. −52 dBm.

Odbiornik nastrojony na 868,3 MHz dekoduje więc bezbłędnie ramki nadawane 200 kHz dalej (868,5 MHz). Zakłócacz nadaje ramkę 60 B co ok. 11,4 ms (ok. 88 ramek/s), z czego bramka przechwytuje ok. 13/s. Przez resztę czasu odbiornik jest zajęty odbiorem albo restartem po wykryciu preambuły. Ramka z Grove, która trafi w ten czas, przepada. Stąd PER 94–100 % niezależnie od odległości zakłócacza i mimo C/I do +29 dB.

Przyczyny: (1) zakłócacz używa tej samej preambuły i tego samego słowa synchronizacji co system, więc jego ramki przechodzą walidację; (2) filtr pośredniej częstotliwości (RxBw 50 kHz) i AFC o paśmie ±83 kHz nie tłumią dostatecznie sygnału z odległości 200 kHz, który przy −52 dBm i tak jest daleko powyżej czułości odbiornika.

- Skan jest wiarygodny tylko na kanale zakłócacza. Wartości na pozostałych kanałach bywają niespójne (np. 8 m: −1 = −38,9 dBm przy zakłócaczu na +2), prawdopodobnie przez zamrożenie AGC/AFC po wykryciu preambuły w trakcie pomiaru.
- Zakłócacz nadaje ramki w formacie systemu (ta sama preambuła i słowo synchronizacji C1 94 C1) przez ok. 90 % czasu. Odbiornik przy dostatecznej mocy dekoduje je jako poprawne ramki obce i jest nimi zajęty. Kontrola 17:38: odbiornik nastrojony na kanał 0 odbierał z poprawnym CRC 60-bajtowe ramki zakłócacza nadawane na +2.
- Sygnał użyteczny z modułu Grove (1,5 m, 14 dBm) ma ok. −28…−30 dBm, czyli ok. 20 dB mniej niż z Nucleo na 1 m w zad. 1. Zakłócenie ma przez to łatwiejsze zadanie.

## Zadanie 4: nadajnik i odbiornik daleko (16.12 wieczór, `measurements/J_daleko/`)

Nadajnik (Grove) i odbiornik (bramka) są fizycznie **2 m** od siebie (ograniczenie kabla Ethernet złotej RPi). Słaby sygnał „jak z daleka” uzyskano, zmniejszając moc Grove do **2 dBm** (minimum modułu).

**Poziom bazowy (bez zakłócania), Grove 2 dBm:**
- przy 1,5 m od bramki: RSSI −32 dBm, 20/20 ramek, PER 0;
- przy 2 m od bramki (pozycja do zad. 4): RSSI −46…−47 dBm, 20/20 ramek, PER 0.

**Odległość równoważna.** Poziom −46 dBm odpowiada w modelu NLOS (P_r(d₀) = −10,1 dBm, n = 3,04) odległości d = 10^((−10,1+46)/(10·3,04)) ≈ **15 m**. W sprawozdaniu zad. 4 opisujemy stanowisko jako: nadajnik i odbiornik 2 m od siebie, moc Grove 2 dBm, poziom sygnału odpowiadający odległości równoważnej ≈ 15 m (NLOS). To −46 dBm, 21 dB nad progiem P_min (−67,9 dBm) i 23 dB słabiej niż sygnał użyteczny w zad. 3 (−23 dBm). Zakłócacz (Nucleo, 14 dBm) jak w zad. 3; komendy z `TXPOWER=2`.

Nie wpisujemy 15 m jako fizycznej odległości nadajnik–odbiornik, bo rzeczywiście wynosi ona 2 m; 15 m to odległość równoważna poziomowi sygnału.

### Zadanie 4 i spójność pomiarów zakłóceń (16.12 wieczór)

Przy słabym sygnale użytecznym (Grove 2 dBm, 2 m, równoważne ≈15 m) zakłócacz +2 w odległości 4 i 16 m **nie zakłócił** odbioru: 50/50 ramek, PER 0. Próba kontrolna z Grove 14 dBm w tym samym układzie też dała PER 0, podczas gdy po południu identyczny warunek (+2, 4 m, Grove 14 dBm) dawał PER 98 %.

Diagnoza (pomiar bramką jako odbiornikiem):
- HackRF potwierdza, że zakłócacz nadaje mocno (kanały +1 i +2, 868,4/868,5 MHz), ramka za ramką.
- Skan bramki widzi ten sygnał (wysokie RSSI na kanale zakłócacza).
- Ale bramka na kanale 0 **nie dekoduje ani jednej ramki obcej** zakłócacza (0 w 7 s), podczas gdy po południu o 17:53 dekodowała 153 w 7 s.

Wniosek: odbiór ramek z sąsiedniego kanału (100–200 kHz) przez odbiornik o paśmie IF 50 kHz i AFC ±83 kHz jest **efektem progowym**, zależnym od dokładnego dostrojenia częstotliwości zakłócacza do pasma synchronizacji odbiornika. Efekt zmieniał się w czasie:
- popołudnie (~17:36–17:58): pełne zakłócanie, +2 PER 94–100 %, −2/−1 PER 98–100 %;
- wczesny wieczór (~21:20–21:27, firmware ze stałym kanałem): częściowe, +1 PER 36–42 %, −1 PER 44–64 %;
- późny wieczór (~21:39+): zanik, +1 i +2 PER 0, 0 ramek obcych.

Prawdopodobna przyczyna dryfu: zmiana offsetu kwarcu Nucleo i bramki (temperatura, reset bramki po zaniku zasilania ~16:05, kolejne przeflashowania). To realna właściwość systemu, istotna dla zespołu badającego bezpieczeństwo: skuteczność zakłócania sąsiedniokanałowego zależy krytycznie od precyzji dostrojenia napastnika do odbiornika, a nie tylko od mocy i odległości.

**Dane do sprawozdania:** zadanie 3 — sesja popołudniowa (reżim zakłócania) plus wczesnowieczorne +1/−1. Zadanie 4 — obserwacja: słaby sygnał użyteczny przy zakłócaczu w tym samym miejscu, PER 0; brak powtarzalnego reżimu zakłócania w sesji wieczornej. Katalogi: `J_blisko_sesja1` (zad. 3), `J_daleko_sesja1` + `J_daleko_kontrola_sesja1` (zad. 4).
