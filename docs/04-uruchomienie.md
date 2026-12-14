# Roller Guard: instrukcja uruchomienia (etap 6b)

> Dla zespołu, który przejmuje system do testów. Sprzęt i połączenia: [03-sprzet.md](03-sprzet.md). Plan testów: [05-testy.md](05-testy.md).

## 0. Dwa warianty

- **A. System przekazany skonfigurowany.** Czujnik ma wgrany firmware z kluczami, na RPi działa usługa bramki, a centrala jest na laptopie zespołu przekazującego. Wystarczą rozdz. 3.3 (centrala), 6 (sprawdzenie) i 7 (obsługa).
- **B. Od zera, z własnymi sekretami.** Zalecane do testów białoskrzynkowych: wtedy żaden klucz nie pochodzi od autorów. Kolejno rozdz. 1–6.

Sekrety (klucze czujników, klucz sieci, CA i certyfikaty, konta panelu) **nie są w repozytorium**. Powstają lokalnie w `secrets/` (prawa 0600, `.gitignore`). Nowe sekrety oznaczają ponowne wgranie firmware czujnika i ponowne wdrożenie bramki.

## 1. Wymagania

**Laptop (centrala, budowanie firmware):** macOS albo Linux, [uv](https://docs.astral.sh/uv/), Docker z Compose v2, `cmake`, `ninja`, `arm-none-eabi-gcc` (np. `brew install --cask gcc-arm-embedded`), [probe-rs](https://probe.rs) (`brew install probe-rs-tools`).

**Raspberry Pi:** Debian 13 z włączonym SPI, `uv` (`gateway/scripts/install-uv.sh`), dostęp SSH z `sudo`.

## 2. Sekrety

```bash
uv run tools/gen_pki.py --host 192.168.88.254       # CA + certyfikaty: broker, panel, backend, bramka gw-01
uv run tools/provision_node.py --addr 1 --name okno-salon   # K_node czujnika 0x0001 i (za pierwszym razem) K_hop sieci
uv run tools/add_panel_user.py admin --generate     # konto panelu, hasło w secrets/central/admin.password
```

- `--host` to adres centrali widziany z bramki. Trafia do SAN certyfikatu brokera. Przy przenosinach (inny adres, GCP) wygeneruj certyfikaty ponownie z nowym `--host`. CA zostaje (`--force` nadpisuje tylko certyfikaty).
- `provision_node.py` zapisuje `secrets/nodes.json` (rejestr dla bramki: klucze, UID, `hop_key`) i `secrets/nodes/node_0001.h` (do wkompilowania w firmware).
- Nie kopiuj nigdzie `secrets/pki/ca.key`. Na RPi trafiają tylko `nodes.json`, `ca.crt`, `gw-01.crt` i `gw-01.key`.

## 3. Centrala (laptop)

```bash
cd central
cp .env.example .env               # porty, ścieżki do sekretów; domyślne wartości działają lokalnie
docker compose up -d --build       # broker (8883), backend (tylko w sieci Compose), panel (443)
docker compose ps                  # backend, broker, panel: running
cd ..
uv run tools/check_broker.py       # broker: odrzuca klienta bez certyfikatu, ACL działa
```

### 3.3 Panel

`https://localhost` (z innej maszyny `https://<adres laptopa>`). Certyfikat pochodzi z CA projektu, więc dodaj `secrets/pki/ca.crt` do zaufanych albo zaakceptuj ostrzeżenie. Logowanie: `admin` i hasło z `secrets/central/admin.password`. Panel pokazuje stan bramki i czujników, alarmy, zdarzenia i historię komend. Komendy to uzbrój, rozbrój, identyfikuj i nowa sesja.

## 4. Bramka (Raspberry Pi)

```bash
tools/deploy_gateway.sh birc@192.168.88.253 gw-01 192.168.88.254
ssh birc@192.168.88.253 journalctl -u roller-guard-gateway -f
```

Skrypt kopiuje kod do `/opt/roller-guard`, sekrety bramki do `/etc/roller-guard` (właściciel `rg-gw`, 0600), instaluje zależności (`uv sync`) i uruchamia usługę systemd `roller-guard-gateway` (utwardzoną: osobne konto, `ProtectSystem=strict`, dostęp tylko do `/dev/spidev0.0`). `sudo` zapyta o hasło.

Konfiguracja usługi: `/etc/roller-guard/gateway.env` (wzór: `gateway/deploy/gateway.env.example`). Najważniejsze zmienne:

| Zmienna | Domyślnie | Znaczenie |
|---------|-----------|-----------|
| `RG_MQTT_HOST` | `192.168.88.254` | adres brokera, musi być w SAN jego certyfikatu |
| `RG_HOPPING` | `1` | skakanie po 5 kanałach. `0` = tylko 868,3 MHz (do porównań w testach) |
| `RG_POLL_INTERVAL_S` | `5` | odstęp odpytywania czujnika. Utrata nadzoru po 3 brakach odpowiedzi |
| `RG_ARMED_DEFAULT` | `1` | czujniki uzbrojone, dopóki centrala ich nie rozbroi |
| `RG_LOG_LEVEL` | `INFO` | `DEBUG` pokazuje każdą ramkę i każdy pomiar tła |

Po zmianie: `sudo systemctl restart roller-guard-gateway`.

**Bez sprzętu** (na laptopie): `cd gateway && uv run python -m service --sim --sim-events 10 --mqtt-host localhost`. Uruchamia wirtualny czujnik w symulowanym eterze, z kanałami i skakaniem.

## 5. Czujnik (firmware)

```bash
cd node/firmware
cmake --preset Debug -DRG_NODE=0001                 # nagłówek z kluczami: secrets/nodes/node_0001.h
cmake --build build/Debug --target roller_node
probe-rs download --chip STM32U545RE build/Debug/roller_node.elf
probe-rs reset --chip STM32U545RE
```

Konsola: port ST-Link, 115200 8N1. Na starcie czujnik wypisuje UID i wynik samotestu: `Samotest: OK (0 błędów)`. Przy błędzie samotestu czujnik **nie nadaje**: miga LED1 i LED3.

**Przypięcie UID** (zalecane: bramka odrzuci JOIN z innej płytki z tym samym kluczem i zgłosi `uid_mismatch`):

```bash
uv run tools/provision_node.py --addr 1 --uid <UID z konsoli>    # klucz bez zmian
tools/deploy_gateway.sh birc@192.168.88.253 gw-01 192.168.88.254   # nowy nodes.json na bramkę
```

Cel `lab_selftest` (zamiast `roller_node`) wypisuje UID, uruchamia samotest i mierzy czasy kryptografii. Przy 4 MHz zamknięcie ramki AES-CCM trwa 5,4 ms, a otwarcie 5,7 ms.

**Uwaga: regeneracja kodu w STM32CubeMX.** Plik `firmware.ioc` nie ma włączonych modułów AES, HASH i RNG. Włączyliśmy je ręcznie w `Core/Inc/stm32u5xx_hal_conf.h` (trzy linie z komentarzem `Roller Guard`). Po regeneracji z CubeMX przywróć te linie, inaczej kompilacja się nie powiedzie. Kod aplikacji jest poza plikami generowanymi (`apps/`, `modules/`).

## 6. Sprawdzenie, że wszystko działa

| Krok | Oczekiwany wynik | Gdzie widać |
|------|------------------|-------------|
| reset czujnika | `Samotest: OK`, potem `-> JOIN_REQ (próba 1, seria 5 kanałów)` i `<- JOIN_ACK ... skakanie TAK` | konsola czujnika, LED1 świeci |
| | `JOIN: fw 0100, sesja oczekująca`, potem `sesja ... potwierdzona` | log bramki |
| ok. 20 s pracy | czujnik `ok`, bramka `online`, brak alarmów. Co 5 s POLL → STATUS | panel; konsola `<- POLL fcnt N -> STATUS` |
| B1 jeden raz | zdarzenie z 1 impulsem, bez alarmu | panel: zdarzenia |
| B1 trzy razy w 2 s (uzbrojony) | alarm `intrusion_fast` (krytyczny), LED3 miga 5 Hz | panel: alarmy, baner |
| B2 | zdarzenie TAMPER: przy otwarciu alarm `tamper` (krytyczny), przy zamknięciu `tamper_closed` (informacja) | panel |
| rozbrój w panelu | komenda `done`, LED3 gaśnie. Impulsy nie dają już alarmu | panel: komendy |
| odłączenie zasilania czujnika | po 15–20 s (trzy kolejne odpytania bez odpowiedzi) alarm `supervision_lost` | panel, log bramki |
| ponowne podłączenie | JOIN w kilka sekund, `supervision_restored` | panel |
| zatrzymanie bramki (`systemctl stop`) | bramka `offline` (Last Will brokera), alarm `gateway_offline` | panel |
| B3 | stan czujnika: sesja, kanał, korekta zegara sieci, liczniki radia i odrzuceń | konsola |

## 7. Obsługa

- **Logi bramki:** `journalctl -u roller-guard-gateway -f`. Każdy alarm ma linię `ALARM <rodzaj>`, a każde odrzucenie ramki linię z przyczyną.
- **Logi centrali:** `docker compose logs -f backend broker` w `central/`.
- **Nowa sesja czujnika:** komenda w panelu (REKEY) albo reset płytki. Sesje odnawiają się też same co 24 h.
- **Wymiana klucza czujnika:** `tools/provision_node.py --addr 1 --rotate`, potem flash czujnika i wdrożenie bramki.
- **Nowy klucz sieci `K_hop`:** usuń pole `hop_key` z `secrets/nodes.json`, uruchom `provision_node.py` dla każdego czujnika, wgraj firmware wszystkich czujników i wdróż bramkę.
- **Kolejne konto panelu / usunięcie:** `tools/add_panel_user.py <nazwa>` / `--delete`. Backend czyta plik przy starcie (`docker compose restart backend`).

## 8. Najczęstsze problemy

| Objaw | Przyczyna i rozwiązanie |
|-------|-------------------------|
| Czujnik ciągle wysyła JOIN_REQ, bramka nic nie loguje | bramka nie działa albo inny `K_node` / `K_hop` niż w firmware (nowe sekrety bez ponownego flashowania). Sprawdź `journalctl`. Wgraj firmware i wdróż bramkę z tego samego `secrets/` |
| Bramka loguje `odrzucona ramka: JOIN_REQ odrzucony` | klucz w czujniku inny niż w `nodes.json` na bramce |
| Bramka nie startuje: `brak hop_key` | stary `nodes.json`. Uruchom `provision_node.py --addr N` (dopisze `hop_key`) i wgraj firmware, albo `RG_HOPPING=0` |
| Kompilacja firmware: `Nagłówek węzła bez klucza sieci K_hop` | nagłówek z wcześniejszej wersji. Uruchom ponownie `provision_node.py --addr N` |
| Bramka nie łączy się z brokerem (błąd weryfikacji certyfikatu TLS) | adres brokera spoza SAN certyfikatu. `gen_pki.py --host <adres> --force`, potem restart centrali i wdrożenie bramki |
| Panel: ostrzeżenie o certyfikacie | certyfikat z CA projektu, dodaj `secrets/pki/ca.crt` do zaufanych |
| RSSI zawsze 0 dBm, gubione pojedyncze ramki | płytki za blisko siebie, rozsuń na 1–2 m ([03-sprzet.md](03-sprzet.md) rozdz. 6) |
| `uid_mismatch` w panelu | firmware z tym kluczem wgrany na inną płytkę. Przypnij nowy UID (rozdz. 5) albo wgraj właściwą płytkę |

## 9. Przed przekazaniem (zespół przekazujący)

- Zmień hasło konta na RPi i wyłącz logowanie hasłem przez SSH (`PasswordAuthentication no`). Hasło konta było podawane w trakcie prac.
- Zainstaluj bramkę jako usługę (`tools/deploy_gateway.sh`) zamiast uruchomienia z katalogu domowego.
- Zdecyduj, czy zespół testujący dostaje gotowe sekrety (wariant A), czy generuje własne (wariant B).
- Opcjonalnie: zabezpieczenie odczytu flash czujnika (RDP poziom 1, `STM32_Programmer_CLI ... -ob RDP=0x55`). Teraz go **nie ma**: kto ma fizyczny dostęp do SWD, odczyta `K_node` i `K_hop` tego czujnika ([05-testy.md](05-testy.md), ryzyka).
