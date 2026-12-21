# Roller Guard: uruchomienie

Dla zespołu, który przejmuje system do testów. Sprzęt: [03-sprzet.md](03-sprzet.md), plan testów: [05-testy.md](05-testy.md).

## 0. Dwa warianty

- **A. System skonfigurowany:** czujnik ma firmware z kluczami, na RPi działa usługa bramki. Wystarczy uruchomić centralę (rozdz. 3) i sprawdzić działanie (rozdz. 6).
- **B. Od zera, z własnymi sekretami:** zalecane do testów, bo wtedy żaden klucz nie pochodzi od autorów. Rozdziały 1–6 po kolei.

Sekrety (klucze, certyfikaty, konta panelu) **nie są w repozytorium**. Powstają w `secrets/` (prawa 0600). Po wygenerowaniu nowych trzeba ponownie wgrać firmware czujnika i wdrożyć bramkę.

## 1. Wymagania

- **Laptop:** macOS albo Linux, [uv](https://docs.astral.sh/uv/), Docker z Compose v2, `cmake`, `ninja`, `arm-none-eabi-gcc`, [probe-rs](https://probe.rs).
  ```bash
  brew install cmake ninja probe-rs-tools && brew install --cask gcc-arm-embedded
  ```
- **Raspberry Pi:** Debian z włączonym SPI, `uv` (`gateway/scripts/install-uv.sh`), SSH z `sudo`.

## 2. Sekrety

```bash
uv run tools/gen_pki.py --host 192.168.88.254               # CA i certyfikaty: broker, panel, backend, bramka gw-01
uv run tools/provision_node.py --addr 1 --name okno-salon   # klucz czujnika 0x0001 (i za pierwszym razem K_hop)
uv run tools/add_panel_user.py admin --generate             # konto panelu, hasło w secrets/central/admin.password
```

- `--host` to adres centrali widziany z bramki (trafia do certyfikatu brokera). Po zmianie adresu wygeneruj certyfikaty ponownie z `--force`.
- `provision_node.py` tworzy `secrets/nodes.json` (dla bramki) i `secrets/nodes/node_0001.h` (dla firmware).
- `secrets/pki/ca.key` nie opuszcza laptopa. Na RPi trafiają tylko `nodes.json`, `ca.crt`, `gw-01.crt` i `gw-01.key`.

## 3. Centrala (laptop)

```bash
cd central
cp .env.example .env
docker compose up -d --build       # broker (8883), backend, panel (443)
docker compose ps                  # wszystkie: running
cd ..
uv run tools/check_broker.py       # broker odrzuca klienta bez certyfikatu, ACL działa
```

Panel: `https://localhost` (z innej maszyny: `https://<adres laptopa>`). Dodaj `secrets/pki/ca.crt` do zaufanych albo zaakceptuj ostrzeżenie. Login `admin`, hasło z `secrets/central/admin.password`.

## 4. Bramka (Raspberry Pi)

```bash
tools/deploy_gateway.sh birc@192.168.88.253 gw-01 192.168.88.254
ssh birc@192.168.88.253 journalctl -u roller-guard-gateway -f
```

Skrypt kopiuje kod do `/opt/roller-guard`, sekrety do `/etc/roller-guard` i uruchamia usługę `roller-guard-gateway` (osobne konto, dostęp tylko do SPI). `sudo` zapyta o hasło.

Konfiguracja: `/etc/roller-guard/gateway.env`, po zmianie `sudo systemctl restart roller-guard-gateway`.

| Zmienna | Domyślnie | Znaczenie |
|---------|-----------|-----------|
| `RG_MQTT_HOST` | `192.168.88.254` | adres brokera |
| `RG_HOPPING` | `1` | skakanie po kanałach; `0` = tylko 868,3 MHz |
| `RG_POLL_INTERVAL_S` | `5` | odstęp odpytywania |
| `RG_ARMED_DEFAULT` | `1` | czujniki uzbrojone, dopóki centrala ich nie rozbroi |
| `RG_LOG_LEVEL` | `INFO` | `DEBUG` pokazuje każdą ramkę |

Bez sprzętu: `cd gateway && uv run python -m service --sim --sim-events 10 --mqtt-host localhost` (wirtualny czujnik).

## 5. Czujnik (firmware)

```bash
cd node/firmware
cmake --preset Debug -DRG_NODE=0001
cmake --build build/Debug --target roller_node
probe-rs download --chip STM32U545RE build/Debug/roller_node.elf
probe-rs reset --chip STM32U545RE
```

Konsola: port ST-Link, 115200 8N1. Na starcie: UID i `Samotest: OK (0 błędów)`. Przy błędzie samotestu czujnik nie nadaje, a LED1 i LED3 migają.

Przypięcie UID (bramka odrzuci wtedy JOIN z innej płytki z tym samym kluczem):

```bash
uv run tools/provision_node.py --addr 1 --uid <UID z konsoli>
tools/deploy_gateway.sh birc@192.168.88.253 gw-01 192.168.88.254
```

**Po regeneracji kodu w STM32CubeMX** przywróć w `Core/Inc/stm32u5xx_hal_conf.h` trzy linie oznaczone komentarzem `Roller Guard` (moduły AES, HASH, RNG), inaczej kompilacja się nie powiedzie.

## 6. Sprawdzenie

| Krok | Oczekiwany wynik | Gdzie |
|------|------------------|-------|
| reset czujnika | `Samotest: OK`, `JOIN_REQ`, `JOIN_ACK ... skakanie TAK` | konsola, LED1 świeci |
| | `JOIN: fw 0100, sesja oczekująca`, potem `sesja ... potwierdzona` | log bramki |
| ok. 20 s pracy | czujnik `ok`, bramka `online`, brak alarmów | panel |
| B1 raz | zdarzenie z 1 impulsem, bez alarmu | panel: zdarzenia |
| B1 trzy razy w 2 s (uzbrojony) | alarm `intrusion_fast`, LED3 miga | panel: alarmy |
| B2 | alarm `tamper` przy otwarciu, `tamper_closed` przy zamknięciu | panel |
| rozbrój w panelu | komenda `done`, LED3 gaśnie, impulsy bez alarmu | panel: komendy |
| odłączenie zasilania czujnika | po 15–20 s `supervision_lost` | panel, log bramki |
| ponowne podłączenie | JOIN w kilka sekund, `supervision_restored` | panel |
| zatrzymanie bramki | bramka `offline`, alarm `gateway_offline` | panel |
| B3 | sesja, kanał, liczniki radia i odrzuceń | konsola |

## 7. Obsługa

- **Logi bramki:** `journalctl -u roller-guard-gateway -f` (linie `ALARM <rodzaj>` i `odrzucona ramka: <przyczyna>`).
- **Logi centrali:** `docker compose logs -f backend broker` w `central/`.
- **Nowa sesja czujnika:** REKEY w panelu albo reset płytki (sama odnawia się co 24 h).
- **Nowy klucz czujnika:** `tools/provision_node.py --addr 1 --rotate`, potem firmware i wdrożenie bramki.
- **Nowy `K_hop`:** usuń `hop_key` z `secrets/nodes.json`, uruchom `provision_node.py` dla każdego czujnika, wgraj firmware wszystkich czujników i wdróż bramkę.
- **Konta panelu:** `tools/add_panel_user.py <nazwa>` albo `--delete`, potem `docker compose restart backend`.

## 8. Typowe problemy

| Objaw | Rozwiązanie |
|-------|-------------|
| Czujnik ciągle wysyła JOIN_REQ, bramka milczy | bramka nie działa albo ma inne klucze niż firmware: wgraj firmware i wdróż bramkę z tego samego `secrets/` |
| Bramka: `JOIN_REQ odrzucony` | klucz w czujniku inny niż w `nodes.json` |
| Bramka nie startuje: `brak hop_key` | uruchom `provision_node.py --addr N` i wgraj firmware albo ustaw `RG_HOPPING=0` |
| Kompilacja: `Nagłówek węzła bez klucza sieci K_hop` | uruchom ponownie `provision_node.py --addr N` |
| Bramka nie łączy się z brokerem (błąd certyfikatu) | adres brokera spoza certyfikatu: `gen_pki.py --host <adres> --force`, restart centrali, wdrożenie bramki |
| RSSI zawsze 0 dBm, giną pojedyncze ramki | płytki za blisko: rozsuń na 1–2 m |
| `uid_mismatch` | firmware z tym kluczem jest na innej płytce: przypnij nowy UID albo użyj właściwej płytki |

## 9. Przed przekazaniem

- Zmień hasło konta na RPi i wyłącz logowanie hasłem przez SSH (`PasswordAuthentication no`).
- Ustal, czy zespół testujący dostaje gotowe sekrety (A), czy generuje własne (B).
- Opcjonalnie włącz blokadę odczytu Flash czujnika (`STM32_Programmer_CLI ... -ob RDP=0x55`). Teraz jest **wyłączona**: kto ma dostęp do SWD, odczyta klucze tego czujnika.
