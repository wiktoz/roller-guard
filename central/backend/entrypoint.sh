#!/bin/sh
# Klucze i plik haseł są montowane z hosta z prawami 0600 właściciela hosta. Kopiujemy je na tmpfs
# z właścicielem 'rg' i od razu porzucamy uprawnienia roota.
set -eu
install -d -o rg -m 0700 /run/rg
install -o rg -m 0400 /pki/ca.crt /run/rg/ca.crt
install -o rg -m 0400 /pki/backend.crt /run/rg/backend.crt
install -o rg -m 0400 /pki/backend.key /run/rg/backend.key
install -o rg -m 0400 /secrets/users.json /run/rg/users.json
chown rg /data
export RG_PKI_CA=/run/rg/ca.crt RG_PKI_CERT=/run/rg/backend.crt RG_PKI_KEY=/run/rg/backend.key RG_USERS_FILE=/run/rg/users.json
exec setpriv --reuid=rg --regid=rg --clear-groups --inh-caps=-all \
    /app/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips '*'
