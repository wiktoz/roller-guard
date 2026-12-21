# Roller Guard

System linkowych czujników otwarcia rolet z zabezpieczonym łączem radiowym 868 MHz (BIRC 26Z, temat 3).

Czujnik (Nucleo-U545RE) wysyła impulsy z linki przez radio do bramki (Raspberry Pi + RFM95):
FSK 868 MHz, AES-128-CCM, sesje z wzajemnym uwierzytelnieniem, ochrona przed powtórzeniem i opóźnieniem,
skakanie po 5 kanałach, nadzór łącza i wykrywanie zagłuszania. Bramka przekazuje je przez MQTT po TLS do centrali, która analizuje impulsy, podnosi alarmy i udostępnia panel operatora.

## Dokumentacja

| Dokument | Zawartość |
|----------|-----------|
| [INSTRUKCJA.md](INSTRUKCJA.md) | **prosta instrukcja uruchomienia krok po kroku (zacznij tutaj)** |
| [docs/01-architektura.md](docs/01-architektura.md) | architektura, decyzje projektowe z uzasadnieniem, model zagrożeń, zakres |
| [docs/02-protokol.md](docs/02-protokol.md) | specyfikacja protokołu radiowego (w tym skakanie po kanałach) i kanału MQTT |
| [docs/03-sprzet.md](docs/03-sprzet.md) | sprzęt, połączenia, parametry radia, uwagi z testów na sprzęcie |
| [docs/04-uruchomienie.md](docs/04-uruchomienie.md) | instrukcja uruchomienia od zera (etap 6b), sprawdzenie działania, typowe problemy |
| [docs/05-testy.md](docs/05-testy.md) | plan testów bezpieczeństwa dla zespołu testującego, znane ograniczenia, wykonane testy |
| [docs/06-pomiary-lacza.md](docs/06-pomiary-lacza.md) | procedura pomiarów łącza radiowego (etap 3) |

## Struktura

```text
common/          stałe wspólne dla C i Pythona: radio_params.h, rg_protocol.h, rg_test_vectors.h
node/firmware/   czujnik: firmware STM32U545 (CMake); apps/roller_node.c = czujnik, modules/ = protokół, krypto, radio
gateway/         bramka (Python): proto/ (protokół), service/ (usługa + symulator), radio/ (SX1276), deploy/
central/         centrala (Docker Compose): broker/ (Mosquitto), backend/ (FastAPI), frontend/ (React + Caddy)
tools/           PKI, provisioning czujników, konta panelu, wdrożenie bramki, testy brokera
measurements/    wyniki pomiarów łącza (etap 3)
secrets/         klucze i certyfikaty: generowane lokalnie, poza repozytorium
docs/            dokumentacja
```

## Szybki start

Wymagania na laptopie: [uv](https://docs.astral.sh/uv/), Docker z Compose, toolchain ARM (niżej).

### 1. Sekrety (raz)

```bash
uv run tools/gen_pki.py --host 192.168.88.254     # CA + certyfikaty: broker, panel, backend, bramka gw-01
                                                  # --host: adres centrali widziany przez bramkę (SAN)
uv run tools/provision_node.py --addr 1 --name okno-salon   # klucz czujnika 0x0001 (+ klucz sieci K_hop)
uv run tools/add_panel_user.py admin              # konto panelu (hasło argon2id); --generate = losowe hasło
```

Pliki trafiają do `secrets/` (prawa 0600, w `.gitignore`). Szczegóły w nagłówkach skryptów.

### 2. Centrala (broker MQTT, backend, panel)

```bash
cd central
cp .env.example .env
docker compose up -d --build
cd ..
uv run tools/check_broker.py                      # testy bezpieczeństwa brokera (mTLS, ACL)
```

Panel: <https://localhost> (certyfikat z CA projektu: `secrets/pki/ca.crt` można dodać do zaufanych).

### 3. Bramka

```bash
cd gateway
uv run pytest                                     # protokół + bramka w symulowanym eterze (scenariusze ataków)
uv run python -m service --sim --sim-events 10 --mqtt-host localhost   # demo bez sprzętu: wirtualny czujnik
uv run python -m proto.vectors                    # regeneracja common/rg_test_vectors.h po zmianie protokołu
```

Na Raspberry Pi (RFM95 na SPI0, CE0) bramka działa jako usługa systemd (konfiguracja: `/etc/roller-guard/gateway.env`,
np. `RG_HOPPING=0` wyłącza skakanie po kanałach):

```bash
tools/deploy_gateway.sh birc@192.168.88.253 gw-01 192.168.88.254   # kod + sekrety bramki + usługa
ssh birc@192.168.88.253 journalctl -u roller-guard-gateway -f
```

### 4. Czujnik: firmware

```bash
brew install cmake ninja
brew install --cask gcc-arm-embedded
brew install probe-rs-tools

cd node/firmware
cmake --preset Debug -DRG_NODE=0001               # klucz z secrets/nodes/node_0001.h
cmake --build build/Debug --target roller_node    # albo lab_selftest: samotest + UID płytki
probe-rs download --chip STM32U545RE build/Debug/roller_node.elf
probe-rs reset --chip STM32U545RE
```

Konsola czujnika: port szeregowy ST-Link (np. `/dev/cu.usbmodem*`), 115200 8N1. Przy starcie czujnik
wypisuje UID i wynik samotestu kryptografii; UID przypnij do węzła: `tools/provision_node.py --addr 1 --uid <UID>`.
Przyciski shieldu: B1 = impuls z linki, B2 = styk sabotażowy obudowy, B3 = stan na konsolę.
