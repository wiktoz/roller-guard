# /// script
# requires-python = ">=3.11"
# ///
"""Provisioning czujnika: losowy klucz K_node (AES-128) i wpis w rejestrze bramki.

Przy pierwszym uruchomieniu powstaje też klucz sieci K_hop (skakanie po kanałach, docs/02-protokol.md
rozdz. 8.5), wspólny dla bramki i wszystkich czujników tej instalacji.

    uv run tools/provision_node.py --addr 1 --name okno-salon
    uv run tools/provision_node.py --addr 1 --uid 0039002B3133510537363436   # przypięcie UID
    uv run tools/provision_node.py --addr 1 --rotate                         # nowy klucz

Wynik (poza repozytorium, prawa 0600):
    secrets/nodes.json              rejestr węzłów dla bramki: adres, nazwa, klucz, UID + hop_key sieci
    secrets/nodes/node_0001.h       adres, klucz i K_hop do wkompilowania w firmware tego czujnika

Klucz powstaje z os.urandom (CSPRNG systemu) i trafia tylko do tych dwóch plików.
Każdy czujnik ma własny klucz, więc wydobycie klucza z jednego nie zagraża pozostałym.
K_hop jest wspólny: jego wydobycie ujawnia tylko kolejność kanałów (dostępność), nie treść ani
autentyczność ramek, które chronią K_node i klucze sesji.
Jeśli --uid nie jest podany, bramka przyjmie dowolny UID i zgłosi to ostrzeżeniem.
"""
import argparse
import json
import os
import secrets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS = os.path.join(ROOT, "secrets")
KEY_LEN, UID_LEN = 16, 12


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o600)


def c_bytes(hex_text):
    return ", ".join(f"0x{b:02X}" for b in bytes.fromhex(hex_text))


def c_header(node, hop_key):
    hex_bytes = c_bytes(node["key"])
    return (
        f"/* Czujnik 0x{node['addr']:04X} ({node['name']}). SEKRET: nie commitować, nie udostępniać.\n"
        f" * Wygenerowane przez tools/provision_node.py */\n"
        f"#ifndef RG_NODE_CONFIG_H\n#define RG_NODE_CONFIG_H\n\n#include <stdint.h>\n\n"
        f"#define RG_NODE_ADDR 0x{node['addr']:04X}\n"
        f"static const uint8_t RG_NODE_KEY[16] = {{ {hex_bytes} }};\n"
        f"#define RG_HAVE_HOP_KEY 1\n"
        f"static const uint8_t RG_HOP_KEY[16] = {{ {c_bytes(hop_key)} }};   /* klucz sieci: skakanie po kanałach */\n\n"
        f"#endif /* RG_NODE_CONFIG_H */\n"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--addr", required=True, type=lambda s: int(s, 0), help="adres węzła 0x0001..0xFFFE")
    ap.add_argument("--name", help="opis, np. okno-salon")
    ap.add_argument("--uid", help="UID mikrokontrolera, 24 znaki hex (firmware pokazuje go przy starcie)")
    ap.add_argument("--rotate", action="store_true", help="wygeneruj nowy klucz dla istniejącego węzła")
    args = ap.parse_args()

    if not 0x0001 <= args.addr <= 0xFFFE:
        ap.error("adres musi być w zakresie 0x0001..0xFFFE (0x0000 to bramka, 0xFFFF zarezerwowany)")
    if args.uid is not None and len(bytes.fromhex(args.uid)) != UID_LEN:
        ap.error(f"UID musi mieć {UID_LEN} bajtów ({2 * UID_LEN} znaków hex)")

    os.makedirs(os.path.join(SECRETS, "nodes"), exist_ok=True)
    os.chmod(SECRETS, 0o700)
    registry_path = os.path.join(SECRETS, "nodes.json")
    registry = {"version": 1, "nodes": []}
    if os.path.exists(registry_path):
        with open(registry_path, encoding="utf-8") as f:
            registry = json.load(f)

    if not registry.get("hop_key"):
        registry["hop_key"] = secrets.token_bytes(KEY_LEN).hex()
        print("Wygenerowano klucz sieci K_hop (skakanie po kanałach): skopiuj nodes.json na bramkę")

    node = next((n for n in registry["nodes"] if n["addr"] == args.addr), None)
    if node is None:
        node = {"addr": args.addr, "name": args.name or f"czujnik-{args.addr}", "key": None, "uid": None}
        registry["nodes"].append(node)
        print(f"Nowy węzeł 0x{args.addr:04X}")
    if node["key"] is None or args.rotate:
        node["key"] = secrets.token_bytes(KEY_LEN).hex()
        print("Wygenerowano nowy klucz K_node" + (" (stary przestaje działać, przeflashuj czujnik)" if args.rotate else ""))
    if args.name:
        node["name"] = args.name
    if args.uid is not None:
        node["uid"] = args.uid.upper()
        print(f"Przypięty UID {node['uid']}")

    registry["nodes"].sort(key=lambda n: n["addr"])
    write_private(registry_path, json.dumps(registry, indent=2) + "\n")
    header_path = os.path.join(SECRETS, "nodes", f"node_{args.addr:04X}.h")
    write_private(header_path, c_header(node, registry["hop_key"]))
    print(f"Zapisano {registry_path}\nZapisano {header_path}")


if __name__ == "__main__":
    main()
