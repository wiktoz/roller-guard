#!/usr/bin/env bash
# Etap 3, badanie łącza radiowego: uruchamianie pomiarów na obu RPi z laptopa.
#
#   export RX=birc@192.168.88.253        # bramka: RPi + RFM95W (odbiornik, rx.py)
#   export TX=birc@192.168.88.248        # złota RPi 4 (birc2) + Grove LoRa Radio 868 MHz na UART (sygnał w zad. 3-4)
#
#   tools/stage3.sh deploy                      # kod do ~/rg-meas na obu RPi i uv sync
#   tools/stage3.sh rx-stop                     # zatrzymanie usługi bramki (radio jest potrzebne pomiarom)
#   tools/stage3.sh grove-check                 # czy moduł Grove odpowiada (RegVersion = 0x12)
#   tools/stage3.sh plan LOS 1,2,4,8,16,32,64   # zad. 1-2: kolejne serie z Nucleo (B1) = kolejne odległości;
#                                               # odbiornik działa na bramce w tle, laptop można odłączyć
#   tools/stage3.sh log LOS                     # podgląd odbiornika (Ctrl+C zamyka tylko podgląd)
#   tools/stage3.sh stop                        # przerwanie odbiornika w tle (bieżący punkt się zapisze)
#   tools/stage3.sh jam J+1 4 J_blisko "TX-RX 1,5 m"   # zad. 3-4: jeden punkt, zakłócacz (Nucleo, B2) 4 m od RX;
#                                               # 30 s odliczania na ustawienie Nucleo (WAIT=… zmienia)
#   TXPOWER=2 tools/stage3.sh jam ...           # moc Grove [dBm] (domyślnie 14), np. do „daleko” w zad. 4
#   tools/stage3.sh fetch                       # wyniki do measurements/ w repozytorium
#   tools/stage3.sh rx-start                    # usługa bramki z powrotem
#
# Kod trafia do ~/rg-meas (nie do /opt/roller-guard ani ~/roller-guard). SSH_OPTS domyślnie używa
# klucza secrets/ssh/rpi_ed25519; złota RPi potrzebuje go w authorized_keys (ssh-copy-id).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RX=${RX:-birc@192.168.88.253}
TX=${TX:-birc@192.168.88.248}      # złota RPi (birc2), adres z DHCP: sprawdź birc2.local
SSH_OPTS=${SSH_OPTS:--i $ROOT/secrets/ssh/rpi_ed25519}
DIR=rg-meas
COUNT=${COUNT:-50}                  # ramek w serii w zad. 3-4 (co 500 ms: 25 s na punkt)
PORT=${PORT:-/dev/serial0}          # UART modułu Grove na złotej RPi
UV='PATH=$HOME/.local/bin:$PATH uv'

need_tx() { [[ -n "$TX" ]] || { echo "ustaw TX=user@złota-rpi"; exit 1; }; }
on() { local host=$1; shift; ssh $SSH_OPTS "$host" "$@"; }

cmd=${1:-}
shift || true
case "$cmd" in
deploy)
    need_tx
    TAR_OPTS=(--no-xattrs --no-mac-metadata)
    [[ $(tar --version) == *bsdtar* ]] || TAR_OPTS=()
    for host in "$RX" "$TX"; do
        echo "== $host"
        tar -C "$ROOT" "${TAR_OPTS[@]}" -czf - --exclude .venv --exclude __pycache__ --exclude .pytest_cache \
            gateway common | on "$host" "mkdir -p ~/$DIR && tar -xzf - -C ~/$DIR"
        on "$host" "cd ~/$DIR/gateway && $UV sync --no-dev -q && echo 'kod w ~/$DIR, uv sync OK'"
    done
    ;;
rx-stop)  ssh -t $SSH_OPTS "$RX" "sudo systemctl stop roller-guard-gateway && echo zatrzymana" ;;
rx-start) ssh -t $SSH_OPTS "$RX" "sudo systemctl start roller-guard-gateway && echo uruchomiona" ;;
grove-check)
    need_tx
    on "$TX" "cd ~/$DIR/gateway && $UV run python -c \"
from radio.sx1276 import load_params
from radio.grove_uart import GroveSX1276
r = GroveSX1276(load_params(), port='$PORT')
print('Grove OK: SX1276 w trybie FSK, %.3f MHz' % (r.frequency / 1e6))
r.close()\""
    ;;
listen) ssh -t $SSH_OPTS "$RX" "cd ~/$DIR/gateway && $UV run python -m measurements.rx --listen" ;;
plan)
    # Odbiornik startuje na bramce w osobnej sesji (setsid): zerwanie SSH ani uśpienie laptopa go nie przerwie.
    label=${1:?użycie: plan LABEL d1,d2,...}; dists=${2:?podaj odległości, np. 1,2,4,8}
    on "$RX" "set -e; out=~/$DIR/measurements/$label; mkdir -p \$out
        if pgrep -f '^[^ ]*python[0-9.]* (-u )?-m measurements[.]rx' >/dev/null; then echo 'odbiornik już działa: tools/stage3.sh stop'; exit 1; fi
        cd ~/$DIR/gateway
        setsid .venv/bin/python -u -m measurements.rx --plan $dists --label $label --out \$out \
            >> \$out/rx.log 2>&1 < /dev/null &
        echo \$! > \$out/rx.pid; echo \"odbiornik w tle (PID \$(cat \$out/rx.pid)), log: \$out/rx.log\""
    exec "$0" log "$label"
    ;;
log)
    label=${1:?użycie: log LABEL}
    echo "(Ctrl+C zamyka tylko podgląd; odbiornik działa dalej)"
    ssh -t $SSH_OPTS "$RX" "d=~/$DIR/measurements/$label; tail --pid=\$(cat \$d/rx.pid) -n 40 -f \$d/rx.log; echo '-- odbiornik zakończył pracę'"
    ;;
stop) on "$RX" "pkill -TERM -f '^[^ ]*python[0-9.]* (-u )?-m measurements[.]rx' && echo 'odbiornik zatrzymany' || echo 'odbiornik nie działał'" ;;
jam)
    need_tx
    label=${1:?użycie: jam J+1 DIST KATALOG [notatka]}; dist=${2:?odległość zakłócacza [m]}
    out=${3:?katalog, np. J_blisko albo J_daleko}; note=${4:-}
    # Odliczanie WAIT s (domyślnie 30): czas na dojście z Nucleo i włączenie zakłócacza (B2). Pomiar mocy
    # na kanałach jest po odliczaniu; rx.py przerywa punkt, jeśli wtedy zakłócacza nie słychać.
    # Sygnały z laptopa: dźwięk "start" po odliczaniu, "koniec" po serii (wtedy B2 = zakłócacz wyłączony).
    beep() { command -v afplay >/dev/null && afplay "/System/Library/Sounds/$1.aiff" 2>/dev/null & }
    wait_s=${WAIT:-30}
    echo "punkt $label, zakłócacz $dist m: masz ${wait_s} s na ustawienie Nucleo i włączenie zakłócacza (B2)"
    for ((i = wait_s; i > 0; i--)); do
        (( i % 5 == 0 || i <= 3 )) && printf '  %s s\n' "$i"
        (( i <= 3 )) && beep Tink
        sleep 1
    done
    beep Glass; echo "start: pomiar mocy na kanałach, potem 50 ramek Grove (ok. 30 s)"
    on "$RX" "cd ~/$DIR/gateway && $UV run python -m measurements.rx --dist $dist --label '$label' --scan \
        --jam-channel ${label#J} --expected $COUNT --max-wait 60 --note '$note' --out ~/$DIR/measurements/$out" &
    rx_pid=$!
    sleep 5                                     # rx.py: start i pomiar RSSI na kanałach -2..+2
    if ! kill -0 $rx_pid 2>/dev/null; then      # odbiornik już skończył: zakłócacz nie nadawał
        wait $rx_pid || true
        beep Basso; echo "punkt pominięty: zakłócacz nie nadawał. Włącz go (B2), sprawdź LED3, uruchom komendę jeszcze raz"
        exit 1
    fi
    on "$TX" "cd ~/$DIR/gateway && $UV run python -m measurements.tx --grove $PORT --count $COUNT ${TXPOWER:+--power $TXPOWER}" | tail -1
    wait $rx_pid
    beep Hero; sleep 0.6; beep Hero
    echo "koniec punktu: wyłącz zakłócacz (B2)"
    ;;
fetch)
    mkdir -p "$ROOT/measurements"
    on "$RX" "tar -C ~/$DIR -czf - measurements" | tar -C "$ROOT" -xzf -
    echo "wyniki: $ROOT/measurements/"; ls "$ROOT/measurements"
    ;;
*)  sed -n '2,20p' "$0"; exit 1 ;;
esac
