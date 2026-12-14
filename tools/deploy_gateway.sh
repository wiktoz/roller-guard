#!/usr/bin/env bash
# Wdrożenie bramki na Raspberry Pi:  tools/deploy_gateway.sh birc@192.168.88.253 [gw-01] [adres_centrali]
#
# Kopiuje kod (gateway/, common/) do /opt/roller-guard, a do /etc/roller-guard tylko sekrety bramki:
# rejestr czujników, CA (sam certyfikat, bez klucza) i certyfikat + klucz tej bramki.
# Na RPi potrzebne: uv (gateway/scripts/install-uv.sh), włączone SPI (raspi-config). sudo pyta o hasło.
set -euo pipefail
TARGET=${1:?użycie: $0 user@host [gw-id] [adres_centrali]}
GW=${2:-gw-01}
CENTRAL=${3:-192.168.88.254}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SSH_OPTS=${SSH_OPTS:-}

for f in secrets/nodes.json secrets/pki/ca.crt "secrets/pki/$GW.crt" "secrets/pki/$GW.key"; do
    [[ -f "$ROOT/$f" ]] || { echo "brak $f (tools/provision_node.py, tools/gen_pki.py)"; exit 1; }
done

STAGE=$(ssh $SSH_OPTS "$TARGET" mktemp -d)
trap 'ssh $SSH_OPTS "$TARGET" "rm -rf $STAGE" >/dev/null 2>&1 || true' ERR    # bez sekretów w /tmp po błędzie
echo ">> kopiuję kod do $TARGET:$STAGE"
# tar zamiast rsync: rsync z macOS (openrsync) potrafił po cichu pominąć zmienione pliki.
export COPYFILE_DISABLE=1                   # bez plików ._* z macOS
TAR_OPTS=(--no-xattrs --no-mac-metadata)
[[ $(tar --version) == *bsdtar* ]] || TAR_OPTS=()
tar -C "$ROOT" "${TAR_OPTS[@]}" -czf - --exclude .venv --exclude __pycache__ --exclude .pytest_cache \
    --exclude '*/measurements/data' gateway common | ssh $SSH_OPTS "$TARGET" "tar -xzf - -C $STAGE"
tar -C "$ROOT/secrets" "${TAR_OPTS[@]}" -czf - nodes.json pki/ca.crt "pki/$GW.crt" "pki/$GW.key" \
    | ssh $SSH_OPTS "$TARGET" "tar -xzf - -C $STAGE && mv $STAGE/pki/* $STAGE/ && rmdir $STAGE/pki"

echo ">> instaluję (sudo)"
# Instalator idzie na RPi jako plik, a sudo dostaje terminal (ssh -t) i może zapytać o hasło.
# Wcześniej skrypt szedł do "sudo bash -s" przez stdin i sudo nie miało skąd czytać hasła.
ssh $SSH_OPTS "$TARGET" "cat > $STAGE/install.sh" <<REMOTE
set -euo pipefail
id rg-gw >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin rg-gw
getent group spi >/dev/null && usermod -aG spi rg-gw
install -d -o root -g root -m 0755 /opt/roller-guard
rsync -a --delete $STAGE/gateway $STAGE/common /opt/roller-guard/
chown -R root:root /opt/roller-guard
install -d -o root -g rg-gw -m 0750 /etc/roller-guard /etc/roller-guard/pki
install -o rg-gw -g rg-gw -m 0600 $STAGE/nodes.json /etc/roller-guard/nodes.json
install -o rg-gw -g rg-gw -m 0644 $STAGE/ca.crt /etc/roller-guard/pki/ca.crt
install -o rg-gw -g rg-gw -m 0644 $STAGE/$GW.crt /etc/roller-guard/pki/$GW.crt
install -o rg-gw -g rg-gw -m 0600 $STAGE/$GW.key /etc/roller-guard/pki/$GW.key
if [[ ! -f /etc/roller-guard/gateway.env ]]; then
    sed -e "s/^RG_GW_ID=.*/RG_GW_ID=$GW/" -e "s/^RG_MQTT_HOST=.*/RG_MQTT_HOST=$CENTRAL/" \
        /opt/roller-guard/gateway/deploy/gateway.env.example > /etc/roller-guard/gateway.env
    chown root:rg-gw /etc/roller-guard/gateway.env; chmod 0640 /etc/roller-guard/gateway.env
fi
UV=\$(command -v uv || echo /home/\${SUDO_USER}/.local/bin/uv)
cd /opt/roller-guard/gateway && UV_PYTHON_INSTALL_DIR=/opt/roller-guard/python "\$UV" sync --frozen --no-dev
install -m 0644 /opt/roller-guard/gateway/deploy/roller-guard-gateway.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now roller-guard-gateway
systemctl restart roller-guard-gateway
rm -rf $STAGE
REMOTE
ssh -t $SSH_OPTS "$TARGET" "sudo bash $STAGE/install.sh"
echo ">> gotowe. Log: ssh $TARGET journalctl -u roller-guard-gateway -f"
