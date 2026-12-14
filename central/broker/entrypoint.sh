#!/bin/sh
# Pliki z hosta są zamontowane tylko do odczytu, a klucz prywatny brokera ma na hoście prawa 0600
# i należy do użytkownika hosta, więc proces mosquitto (uid 1883) nie mógłby go odczytać.
# Root w kontenerze kopiuje konfigurację i certyfikaty do katalogów kontenera z właścicielem
# mosquitto i minimalnymi prawami. Potem startuje broker, który sam porzuca uprawnienia roota.
# Działa tak samo na macOS (Docker Desktop) i na Linuksie (maszyna w GCP).
set -eu
install -o mosquitto -g mosquitto -m 0400 /rg/mosquitto.conf /mosquitto/config/mosquitto.conf
install -o mosquitto -g mosquitto -m 0400 /rg/acl            /mosquitto/config/acl
mkdir -p /run/rg-certs
install -o mosquitto -g mosquitto -m 0444 /pki/ca.crt     /run/rg-certs/ca.crt
install -o mosquitto -g mosquitto -m 0444 /pki/broker.crt /run/rg-certs/broker.crt
install -o mosquitto -g mosquitto -m 0400 /pki/broker.key /run/rg-certs/broker.key
exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
