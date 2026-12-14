"""Rejestr czujników: secrets/nodes.json (tworzy tools/provision_node.py).

Plik zawiera klucze K_node: tylko do odczytu dla użytkownika usługi (0600), nigdy w repozytorium.
"""
import json
import os
import stat
from dataclasses import dataclass

from proto.constants import KEY_LEN, UID_LEN


@dataclass(frozen=True)
class NodeEntry:
    addr: int
    name: str
    key: bytes
    uid: bytes | None           # przypięty UID mikrokontrolera; None = jeszcze nieprzypięty

    @property
    def label(self):
        return f"{self.addr:04X}"

    def __repr__(self):         # klucz nigdy nie trafia do logów
        return f"NodeEntry({self.label}, {self.name!r}, uid={'tak' if self.uid else 'brak'})"


class RegistryError(ValueError):
    pass


def load(path):
    st = os.stat(path)
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise RegistryError(f"{path}: plik z kluczami dostępny dla innych użytkowników, ustaw chmod 600")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("version") != 1:
        raise RegistryError(f"{path}: nieobsługiwana wersja {data.get('version')}")
    nodes = {}
    for n in data["nodes"]:
        key = bytes.fromhex(n["key"])
        uid = bytes.fromhex(n["uid"]) if n.get("uid") else None
        if len(key) != KEY_LEN or (uid is not None and len(uid) != UID_LEN):
            raise RegistryError(f"{path}: zły klucz albo UID węzła {n['addr']}")
        entry = NodeEntry(int(n["addr"]), n.get("name", ""), key, uid)
        if entry.addr in nodes or not 0 < entry.addr < 0xFFFF:
            raise RegistryError(f"{path}: zły albo powtórzony adres {entry.addr}")
        nodes[entry.addr] = entry
    return nodes


def load_hop_key(path):
    """Klucz sieci K_hop (skakanie po kanałach) z pola "hop_key" rejestru albo None, jeśli go nie ma."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not data.get("hop_key"):
        return None
    key = bytes.fromhex(data["hop_key"])
    if len(key) != KEY_LEN:
        raise RegistryError(f"{path}: zły hop_key")
    return key
