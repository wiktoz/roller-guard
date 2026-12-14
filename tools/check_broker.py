# /// script
# requires-python = ">=3.11"
# dependencies = ["paho-mqtt>=2.1", "cryptography>=44"]
# ///
"""Testy bezpieczeństwa brokera MQTT centrali (kanał bramka–centrala).

    uv run tools/check_broker.py                       # broker na localhost:8883
    uv run tools/check_broker.py --host 192.168.1.13   # broker na innym hoście

Sprawdza, że broker:
  - odrzuca klienta bez certyfikatu, z certyfikatem z obcego CA i z TLS 1.2,
  - przepuszcza bramkę we własnych tematach,
  - nie pozwala bramce podszyć się pod inną bramkę, wysłać sobie komendy ani podsłuchać innych bramek.
Używa certyfikatów z secrets/pki (tools/gen_pki.py). Kod wyjścia 0 = wszystkie testy zaliczone.
"""
import argparse
import datetime as dt
import json
import os
import ssl
import tempfile
import threading
import time
import uuid

import paho.mqtt.client as mqtt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKI = os.path.join(ROOT, "secrets", "pki")
WAIT = 1.5


class Client:
    """Klient MQTT, który zapamiętuje odebrane wiadomości i wynik połączenia."""

    def __init__(self, host, port, ctx, name):
        self.connected = threading.Event()
        self.failed = threading.Event()
        self.messages = []
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{name}-{uuid.uuid4().hex[:6]}")
        self.c.tls_set_context(ctx)
        self.c.on_connect = self._on_connect
        self.c.on_message = lambda c, u, m: self.messages.append((m.topic, m.payload))
        try:
            self.c.connect(host, port, keepalive=10)
            self.c.loop_start()
        except (OSError, ssl.SSLError):
            self.failed.set()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        (self.failed if reason_code.is_failure else self.connected).set()

    def ok(self):
        self.connected.wait(3)
        return self.connected.is_set() and not self.failed.is_set()

    def sub(self, topic):
        self.c.subscribe(topic, qos=1)
        time.sleep(0.3)

    def pub(self, topic, payload):
        self.c.publish(topic, json.dumps(payload), qos=1)

    def got(self, topic):
        return any(t == topic for t, _ in self.messages)

    def close(self):
        self.c.loop_stop()
        self.c.disconnect()


def context(cn=None, cert_dir=PKI, ca=os.path.join(PKI, "ca.crt"), max_tls=None):
    ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if max_tls:
        ctx.maximum_version = max_tls
    if cn:
        ctx.load_cert_chain(os.path.join(cert_dir, f"{cn}.crt"), os.path.join(cert_dir, f"{cn}.key"))
    return ctx


def foreign_ca_client_cert(tmp):
    """Certyfikat klienta 'gw-01' podpisany przez obce CA (atakujący zna CN, ale nie ma naszego CA)."""
    now = dt.datetime.now(dt.timezone.utc)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Roller Guard CA")])
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "gw-01")]))
            .issuer_name(ca_name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now).not_valid_after(now + dt.timedelta(days=1)).sign(ca_key, hashes.SHA256()))
    with open(os.path.join(tmp, "gw-01.crt"), "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(os.path.join(tmp, "gw-01.key"), "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=8883)
    args = ap.parse_args()
    results = []

    def check(name, passed):
        results.append((name, passed))
        print(f"  [{'OK ' if passed else 'BŁĄD'}] {name}")

    def connect(cn=None, **kw):
        return Client(args.host, args.port, context(cn, **kw), cn or "anon")

    print(f"Broker {args.host}:{args.port}\n\nUwierzytelnienie:")
    c = connect()
    check("klient bez certyfikatu jest odrzucany", not c.ok())
    c.close()

    with tempfile.TemporaryDirectory() as tmp:
        foreign_ca_client_cert(tmp)
        c = connect("gw-01", cert_dir=tmp)
        check("certyfikat z obcego CA (CN=gw-01) jest odrzucany", not c.ok())
        c.close()

    c = connect("gw-01", max_tls=ssl.TLSVersion.TLSv1_2)
    check("TLS 1.2 jest odrzucany (tylko TLS 1.3)", not c.ok())
    c.close()

    backend, gw = connect("backend"), connect("gw-01")
    check("backend łączy się swoim certyfikatem", backend.ok())
    check("bramka gw-01 łączy się swoim certyfikatem", gw.ok())

    print("\nUprawnienia (ACL):")
    backend.sub("rg/v1/gw/+/node/+/event")
    backend.sub("rg/v1/gw/+/alarm")
    gw.sub("rg/v1/gw/gw-01/cmd")
    gw.sub("rg/v1/gw/+/cmd")
    gw.sub("rg/v1/gw/+/node/+/event")

    gw.pub("rg/v1/gw/gw-01/node/0001/event", {"v": 1, "test": "własny temat"})
    gw.pub("rg/v1/gw/gw-02/alarm", {"v": 1, "test": "podszycie"})
    gw.pub("rg/v1/gw/gw-01/cmd", {"v": 1, "test": "komenda od bramki"})
    backend.pub("rg/v1/gw/gw-01/cmd", {"v": 1, "test": "komenda do gw-01"})
    backend.pub("rg/v1/gw/gw-02/cmd", {"v": 1, "test": "komenda do gw-02"})
    time.sleep(WAIT)

    check("zdarzenie bramki we własnym temacie dociera do backendu",
          backend.got("rg/v1/gw/gw-01/node/0001/event"))
    check("bramka gw-01 nie może publikować jako gw-02", not backend.got("rg/v1/gw/gw-02/alarm"))
    check("komenda backendu dociera do bramki gw-01",
          sum(t == "rg/v1/gw/gw-01/cmd" for t, _ in gw.messages) == 1)
    check("bramka nie czyta komend innej bramki", not gw.got("rg/v1/gw/gw-02/cmd"))
    check("bramka nie czyta zdarzeń (także własnych) z tematów danych", not gw.got("rg/v1/gw/gw-01/node/0001/event"))
    backend.close()
    gw.close()

    failed = [n for n, p in results if not p]
    print(f"\n{len(results) - len(failed)}/{len(results)} testów zaliczonych")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
