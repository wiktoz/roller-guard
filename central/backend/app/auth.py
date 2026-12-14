"""Logowanie do panelu (zagrożenie Z19).

- Użytkownicy i skróty haseł argon2id w pliku secrets/central/users.json (tools/add_panel_user.py),
  montowanym do kontenera tylko do odczytu. Brak haseł w obrazie i w repozytorium.
- Sesja: losowy token 256 b w ciasteczku HttpOnly, Secure, SameSite=Strict. W bazie tylko SHA-256
  tokenu, więc wyciek bazy nie daje działających sesji. Wylogowanie usuwa sesję po stronie serwera.
- Ochrona przed zgadywaniem: najwyżej 5 nieudanych prób na adres IP w 5 minut, stały koszt
  weryfikacji także dla nieistniejącego użytkownika.
"""
import hashlib
import json
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete

from .models import UserSession, utcnow

COOKIE = "rg_session"
FAIL_LIMIT = 5
FAIL_WINDOW_S = 300

_ph = PasswordHasher()
_DUMMY = _ph.hash("nie-ma-takiego-uzytkownika")


def load_users(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {str(k): str(v) for k, v in data.get("users", {}).items()}


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Auth:
    def __init__(self, users, sessionmaker, session_hours=12):
        self.users = users
        self.Session = sessionmaker
        self.ttl = timedelta(hours=session_hours)
        self.fails = defaultdict(deque)

    def blocked(self, ip):
        q = self.fails[ip]
        while q and time.monotonic() - q[0] > FAIL_WINDOW_S:
            q.popleft()
        return len(q) >= FAIL_LIMIT

    def login(self, ip, user, password):
        """Zwraca token sesji albo None."""
        stored = self.users.get(user)
        try:
            ok = _ph.verify(stored or _DUMMY, password) and stored is not None
        except (VerificationError, InvalidHashError):
            ok = False
        if not ok:
            self.fails[ip].append(time.monotonic())
            return None
        self.fails.pop(ip, None)
        token = secrets.token_urlsafe(32)
        with self.Session() as db:
            db.execute(delete(UserSession).where(UserSession.expires < utcnow()))
            db.add(UserSession(token_hash=token_hash(token), user=user, expires=utcnow() + self.ttl))
            db.commit()
        return token

    def user_for(self, token):
        if not token:
            return None
        with self.Session() as db:
            s = db.get(UserSession, token_hash(token))
            if s is None:
                return None
            expires = s.expires if s.expires.tzinfo else s.expires.replace(tzinfo=utcnow().tzinfo)
            if expires < utcnow():
                db.delete(s)
                db.commit()
                return None
            return s.user

    def logout(self, token):
        if token:
            with self.Session() as db:
                db.execute(delete(UserSession).where(UserSession.token_hash == token_hash(token)))
                db.commit()
