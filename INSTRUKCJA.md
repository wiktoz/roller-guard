# Roller Guard: instrukcja uruchomienia

Instrukcja dla zespołu przejmującego projekt. Opisuje kolejne kroki od rozpakowania sprzętu do działającego systemu.

## Zestaw

- **Czujnik:** płytka Nucleo-U545RE z nakładką radiową i anteną.
- **Bramka:** Raspberry Pi z modułem radiowym i anteną.
- **Repozytorium** z kodem i dokumentacją.

Centrala, czyli serwer z panelem w przeglądarce, jest uruchamiana na laptopie.

Zasada działania: czujnik wysyła przez radio informację o ruchu rolety do bramki. Bramka przekazuje ją przez sieć do centrali. Panel pokazuje stan czujnika i alarmy.

```
czujnik  --radio 868 MHz-->  bramka (Raspberry Pi)  --sieć-->  centrala (laptop)  -->  panel w przeglądarce
```

## Przygotowanie

- Laptop i Raspberry Pi muszą być w tej samej sieci. Raspberry Pi należy podłączyć kablem Ethernet.
- Przed włączeniem zasilania trzeba przykręcić anteny do obu płytek. Nadawanie bez anteny może uszkodzić moduł radiowy.
- Czujnik i bramka powinny stać co najmniej 1–2 m od siebie. Położone obok siebie działają gorzej.
- Login i hasło do Raspberry Pi przekazuje zespół, który oddaje projekt.

Na laptopie (macOS albo Linux) potrzebne są:

- [uv](https://docs.astral.sh/uv/) do uruchamiania skryptów w Pythonie,
- Docker z Docker Compose,
- narzędzia do firmware. Na macOS:
  ```bash
  brew install cmake ninja probe-rs-tools
  brew install --cask gcc-arm-embedded
  ```

Na początku należy ustawić w terminalu dwie zmienne. Korzystają z nich wszystkie dalsze polecenia, więc adresy wpisuje się tylko raz.

```bash
export LAPTOP=192.168.88.254       # adres laptopa w sieci, w której jest Raspberry Pi
export RPI=birc@192.168.88.253     # użytkownik i adres Raspberry Pi
```

Wszystkie polecenia uruchamia się z głównego katalogu repozytorium.

## Krok 1. Klucze, certyfikaty i konto do panelu

Każdy zespół generuje własne klucze. Klucze autorów nie są przekazywane.

```bash
uv run tools/gen_pki.py --host $LAPTOP
uv run tools/provision_node.py --addr 1 --name okno-salon
uv run tools/add_panel_user.py admin --generate
```

Wszystko trafia do katalogu `secrets/`. Tego katalogu nie należy dodawać do gita ani nikomu udostępniać. Hasło do panelu jest w pliku `secrets/central/admin.password`.

## Krok 2. Centrala (laptop)

```bash
cd central
cp .env.example .env
docker compose up -d --build
docker compose ps              # trzy usługi: backend, broker, panel, wszystkie "running"
cd ..
```

## Krok 3. Bramka (Raspberry Pi)

Na nowym Raspberry Pi trzeba raz włączyć SPI i zainstalować uv. Na Raspberry Pi przekazanym razem z projektem jest to już zrobione i ten fragment można pominąć.

```bash
ssh -t $RPI 'sudo raspi-config nonint do_spi 0'
scp gateway/scripts/install-uv.sh $RPI:
ssh -t $RPI 'bash install-uv.sh'
```

Wgranie bramki (skrypt zapyta o hasło do `sudo` na Raspberry Pi):

```bash
tools/deploy_gateway.sh $RPI gw-01 $LAPTOP
```

Sprawdzenie:

```bash
ssh $RPI journalctl -u roller-guard-gateway -f
```

W logu powinna być linia `MQTT: połączono`. Podgląd zamyka się klawiszami Ctrl+C. Bramka uruchamia się sama po każdym włączeniu Raspberry Pi.

Jeśli Raspberry Pi zostało przekazane z projektem, a laptop ma inny adres niż `192.168.88.254`, trzeba zmienić adres centrali w ustawieniach bramki. Skrypt wdrożenia nie nadpisuje tego pliku.

```bash
ssh -t $RPI "sudo sed -i 's/^RG_MQTT_HOST=.*/RG_MQTT_HOST=$LAPTOP/' /etc/roller-guard/gateway.env && sudo systemctl restart roller-guard-gateway"
```

## Krok 4. Czujnik (Nucleo)

Nucleo należy podłączyć kablem USB do laptopa i wgrać program:

```bash
cd node/firmware
cmake --preset Debug -DRG_NODE=0001
cmake --build build/Debug --target roller_node
probe-rs download --chip STM32U545RE build/Debug/roller_node.elf
probe-rs reset --chip STM32U545RE
cd ../..
```

Program zostaje na płytce po odłączeniu kabla. Później czujnik potrzebuje tylko zasilania z USB albo z powerbanku.

Komunikaty czujnika są dostępne na porcie szeregowym (115200 bodów). Na macOS:

```bash
screen /dev/cu.usbmodem* 115200      # wyjście: Ctrl+A, potem K
```

Po resecie powinien pojawić się komunikat `Samotest: OK (0 błędów)`, a potem `JOIN_REQ` i `JOIN_ACK`. W logu bramki pojawi się `sesja ... potwierdzona`.

## Krok 5. Sprawdzenie w panelu

1. Panel jest dostępny pod adresem `https://localhost`, a z innego komputera pod `https://<adres laptopa>`.
2. Przeglądarka pokaże ostrzeżenie o certyfikacie, bo certyfikat pochodzi z własnego urzędu certyfikacji wygenerowanego w kroku 1. Ostrzeżenie można zaakceptować albo dodać plik `secrets/pki/ca.crt` do zaufanych.
3. Logowanie: użytkownik `admin`, hasło z pliku `secrets/central/admin.password`.

Po ok. 20 s czujnik powinien mieć stan „połączony”, a bramka „online”.

| Działanie | Oczekiwany wynik |
|-----------|------------------|
| naciśnięcie B1 raz | w panelu pojawia się zdarzenie z 1 impulsem, bez alarmu |
| naciśnięcie B1 trzy razy w ciągu 2 s | alarm „Włamanie: szybkie podnoszenie rolety”, LED3 miga |
| naciśnięcie B2 | alarm „Otwarcie obudowy czujnika”; ponowne naciśnięcie: „Obudowa zamknięta” |
| „Rozbrój” w panelu | komenda „wykonana”, LED3 gaśnie, B1 nie wywołuje już alarmu |
| odłączenie zasilania czujnika | po 15–20 s alarm „Utrata łączności z czujnikiem” |
| ponowne podłączenie czujnika | po kilku sekundach „Łączność z czujnikiem przywrócona” |

## Przyciski i diody czujnika

| Element | Znaczenie |
|---------|-----------|
| B1 | impuls z linki rolety |
| B2 | otwarcie lub zamknięcie obudowy (każde naciśnięcie zmienia stan) |
| B3 | wypisanie stanu czujnika na port szeregowy |
| LED1 | miga: łączenie z bramką; świeci: połączony; krótkie błyski: brak łączności |
| LED2 | błysk przy każdym nadaniu |
| LED3 | świeci: uzbrojony; szybko miga: alarm |

## Wyłączanie i ponowne uruchomienie

- **Centrala:** wyłączenie `cd central && docker compose down`, ponowne uruchomienie `docker compose up -d`.
- **Bramka:** uruchamia się sama razem z Raspberry Pi. Restart: `ssh -t $RPI sudo systemctl restart roller-guard-gateway`.
- **Czujnik:** wystarczy włączyć zasilanie.

## Troubleshooting

| Problem | Co sprawdzić |
|---------|--------------|
| Czujnik ciągle się łączy (LED1 miga), bramka nic nie pokazuje | Czy bramka działa (`journalctl`, krok 3)? Czy czujnik i bramka mają klucze z tego samego katalogu `secrets/`? Po wygenerowaniu nowych kluczy trzeba ponownie wgrać bramkę (krok 3) i czujnik (krok 4) |
| W logu bramki brak `MQTT: połączono` | Czy centrala działa (`docker compose ps`)? Czy `LAPTOP` to adres laptopa widziany z Raspberry Pi? Po zmianie adresu: `uv run tools/gen_pki.py --host <nowy adres> --force`, restart centrali (`docker compose restart`), ponownie krok 3 |
| `probe-rs` nie widzi płytki | Inny kabel USB (niektóre kable tylko ładują) albo inny port |
| Panel się nie otwiera | Czy centrala działa (`docker compose ps`)? Czy adres zaczyna się od `https://`? |
| Czujnik i bramka gubią ramki | Odsunąć je od siebie na 1–2 m |