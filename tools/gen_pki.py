# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=44"]
# ///
"""Własne CA i certyfikaty (ECDSA P-256) dla kanału bramka–centrala i panelu WWW.

    uv run tools/gen_pki.py                          # localhost, broker, adres IP i nazwa laptopa
    uv run tools/gen_pki.py --host rg.example.com    # dodatkowa nazwa, np. docelowa w GCP
    uv run tools/gen_pki.py --gateway gw-02          # certyfikat kolejnej bramki

Wynik w secrets/pki/ (poza repozytorium, klucze z prawami 0600):
    ca.crt / ca.key           urząd certyfikacji: klucz CA trzymamy tylko tutaj
    broker.crt / .key         serwer MQTT (SAN: wszystkie --host)
    panel.crt / .key          serwer HTTPS panelu (te same SAN)
    backend.crt / .key        klient MQTT: backend centrali (CN = nazwa użytkownika w ACL)
    gw-01.crt / .key          klient MQTT: bramka (CN = nazwa użytkownika w ACL)

Istniejące pliki nie są nadpisywane, chyba że podasz --force. Ponowne uruchomienie
z nowym --host wymaga --force, bo zmienia SAN certyfikatów serwerów (CA zostaje).
"""
import argparse
import datetime as dt
import ipaddress
import os
import socket

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "secrets", "pki")
CA_DAYS, LEAF_DAYS = 3 * 365, 365


def lan_hosts():
    """Adres IP laptopa w sieci lokalnej i jego nazwa .local (to pod nimi widzi go bramka)."""
    hosts = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))       # UDP connect nic nie wysyła, tylko wybiera trasę
            hosts.append(s.getsockname()[0])
    except OSError:
        pass
    name = socket.gethostname().split(".")[0]
    if name:
        hosts.append(f"{name}.local")
    return hosts


def new_key():
    return ec.generate_private_key(ec.SECP256R1())


def write_key(path, key):
    data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)


def write_cert(path, cert):
    with open(path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))


def load(path_key, path_crt):
    with open(path_key, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), None)
    with open(path_crt, "rb") as f:
        cert = x509.load_pem_x509_certificate(f.read())
    return key, cert


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Roller Guard"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_ca():
    key = new_key()
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(name("Roller Guard CA")).issuer_name(name("Roller Guard CA"))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                         crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    return key, cert


def make_leaf(ca_key, ca_cert, cn, server, hosts=()):
    key = new_key()
    now = dt.datetime.now(dt.timezone.utc)
    usage = ExtendedKeyUsageOID.SERVER_AUTH if server else ExtendedKeyUsageOID.CLIENT_AUTH
    builder = (x509.CertificateBuilder()
               .subject_name(name(cn)).issuer_name(ca_cert.subject)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=LEAF_DAYS))
               .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
               .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                            data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                            crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
               .add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False))
    if hosts:
        san = []
        for h in hosts:
            try:
                san.append(x509.IPAddress(ipaddress.ip_address(h)))
            except ValueError:
                san.append(x509.DNSName(h))
        builder = builder.add_extension(x509.SubjectAlternativeName(san), critical=False)
    return key, builder.sign(ca_key, hashes.SHA256())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--host", action="append", default=[], help="dodatkowa nazwa/IP serwera (powtarzalne)")
    ap.add_argument("--gateway", action="append", default=[], help="nazwa bramki (powtarzalne), domyślnie gw-01")
    ap.add_argument("--force", action="store_true", help="wystaw certyfikaty od nowa (CA zostaje)")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.chmod(args.out, 0o700)
    path = lambda n: os.path.join(args.out, n)     # noqa: E731

    if os.path.exists(path("ca.key")):
        ca_key, ca_cert = load(path("ca.key"), path("ca.crt"))
        print("CA: istniejące")
    else:
        ca_key, ca_cert = make_ca()
        write_key(path("ca.key"), ca_key)
        write_cert(path("ca.crt"), ca_cert)
        print("CA: nowe")

    hosts = list(dict.fromkeys(["localhost", "127.0.0.1", "broker", "panel", *lan_hosts(), *args.host]))
    leaves = [("broker", True, hosts), ("panel", True, hosts), ("backend", False, ())]
    leaves += [(gw, False, ()) for gw in (args.gateway or ["gw-01"])]

    for cn, server, sans in leaves:
        if os.path.exists(path(f"{cn}.crt")) and not args.force:
            print(f"{cn}: istnieje (pomijam, --force aby wystawić ponownie)")
            continue
        key, cert = make_leaf(ca_key, ca_cert, cn, server, sans)
        write_key(path(f"{cn}.key"), key)
        write_cert(path(f"{cn}.crt"), cert)
        print(f"{cn}: wystawiony" + (f", SAN: {', '.join(sans)}" if sans else ""))

    print(f"\nGotowe: {args.out}")


if __name__ == "__main__":
    main()
