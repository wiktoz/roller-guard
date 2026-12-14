"""Model danych centrali (SQLAlchemy 2). SQLite lokalnie, PostgreSQL (Cloud SQL) w GCP."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Gateway(Base):
    __tablename__ = "gateways"
    gw: Mapped[str] = mapped_column(String(32), primary_key=True)
    state: Mapped[str] = mapped_column(String(16), default="unknown")       # online | offline
    noise_floor_dbm: Mapped[int | None]
    jamming: Mapped[bool] = mapped_column(Boolean, default=False)
    uptime_s: Mapped[int | None]
    last_seen: Mapped[datetime | None]


class Node(Base):
    __tablename__ = "nodes"
    id: Mapped[int] = mapped_column(primary_key=True)
    gw: Mapped[str] = mapped_column(String(32), index=True)
    node: Mapped[str] = mapped_column(String(4), index=True)
    name: Mapped[str] = mapped_column(String(64), default="")
    link: Mapped[str] = mapped_column(String(16), default="unknown")       # ok | lost | joining | unknown
    armed_requested: Mapped[bool | None]
    flags: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[dict] = mapped_column(JSON, default=dict)                # ostatni status z bramki
    last_seen: Mapped[datetime | None]


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    gw: Mapped[str] = mapped_column(String(32))
    node: Mapped[str] = mapped_column(String(4), index=True)
    event_id: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))                           # pulses | tamper
    ts: Mapped[datetime] = mapped_column(index=True)                         # odbiór przez bramkę
    pulses: Mapped[list] = mapped_column(JSON, default=list)                # czasy impulsów (ISO)
    opened: Mapped[bool | None]
    via_poll: Mapped[bool] = mapped_column(Boolean, default=False)
    rssi_dbm: Mapped[int | None]
    flags: Mapped[dict] = mapped_column(JSON, default=dict)
    verdict: Mapped[str] = mapped_column(String(32), default="")            # wynik analizy


class Alarm(Base):
    __tablename__ = "alarms"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))                       # critical | warning | info
    source: Mapped[str] = mapped_column(String(16))                         # gateway | analysis
    gw: Mapped[str | None] = mapped_column(String(32))
    node: Mapped[str | None] = mapped_column(String(4))
    detail: Mapped[str] = mapped_column(String(512), default="")
    acked_at: Mapped[datetime | None]
    acked_by: Mapped[str | None] = mapped_column(String(64))


class Command(Base):
    __tablename__ = "commands"
    cmd_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    gw: Mapped[str] = mapped_column(String(32))
    node: Mapped[str] = mapped_column(String(4))
    action: Mapped[str] = mapped_column(String(16))
    arg: Mapped[int] = mapped_column(Integer, default=0)
    issued_at: Mapped[datetime] = mapped_column(default=utcnow)
    issued_by: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="sent")         # sent | done | rejected | failed
    detail: Mapped[str] = mapped_column(String(256), default="")


class UserSession(Base):
    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)   # SHA-256 tokenu z ciasteczka
    user: Mapped[str] = mapped_column(String(64))
    created: Mapped[datetime] = mapped_column(default=utcnow)
    expires: Mapped[datetime]


def make_db(url):
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
