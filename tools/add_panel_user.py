# /// script
# requires-python = ">=3.12"
# dependencies = ["argon2-cffi>=23.1"]
# ///
"""Konto operatora panelu: skrót argon2id hasła w secrets/central/users.json (0600).

    uv run tools/add_panel_user.py admin            # pyta o hasło dwa razy
    uv run tools/add_panel_user.py admin --delete
    uv run tools/add_panel_user.py admin --generate # losowe hasło zapisane do secrets/central/<user>.password (0600)
Backend czyta plik przy starcie (docker compose restart backend).
"""
import argparse
import getpass
import json
import os
import secrets
import sys

from argon2 import PasswordHasher

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PATH = os.path.join(ROOT, "secrets", "central", "users.json")
MIN_LEN = 12


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("user")
    ap.add_argument("--delete", action="store_true")
    ap.add_argument("--generate", action="store_true", help="wylosuj hasło i zapisz je obok (0600)")
    a = ap.parse_args()

    data = {"users": {}}
    if os.path.exists(PATH):
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
    os.makedirs(os.path.dirname(PATH), mode=0o700, exist_ok=True)
    if a.delete:
        data["users"].pop(a.user, None)
    elif a.generate:
        pw = secrets.token_urlsafe(15)
        pw_path = os.path.join(os.path.dirname(PATH), f"{a.user}.password")
        fd = os.open(pw_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(pw + "\n")
        data["users"][a.user] = PasswordHasher().hash(pw)
        print(f"Hasło zapisane w {pw_path} (zmień je po pierwszym logowaniu: uruchom narzędzie bez --generate)")
    else:
        pw = getpass.getpass(f"Hasło dla {a.user} (min. {MIN_LEN} znaków): ")
        if len(pw) < MIN_LEN or pw != getpass.getpass("Powtórz: "):
            sys.exit("hasło za krótkie albo różne")
        data["users"][a.user] = PasswordHasher().hash(pw)

    fd = os.open(PATH + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(PATH + ".tmp", PATH)
    print(f"Zapisano {PATH}: {', '.join(data['users']) or 'brak kont'}")


if __name__ == "__main__":
    main()
