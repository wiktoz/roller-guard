"""Wiadomości MQTT od bramek -> baza, analiza, alarmy, powiadomienia paneli.

Kontrakt tematów i treści: docs/02-protokol.md, rozdz. 10. Wszystko z sieci jest walidowane:
identyfikatory wyrażeniami regularnymi, rozmiar wiadomości, typy pól. Niepoprawna wiadomość
jest pomijana z wpisem w logu, nigdy nie przerywa pracy.
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from . import analysis
from .models import Alarm, Command, Event, Gateway, Node, utcnow
from .schemas import alarm_out, command_out, event_out, gateway_out, node_out

log = logging.getLogger("rg.ingest")

MAX_PAYLOAD = 8192
GW_RE = re.compile(r"^[a-z0-9-]{1,32}$")
NODE_RE = re.compile(r"^[0-9A-F]{4}$")
TOPIC_RE = re.compile(r"^rg/v1/gw/([^/]+)/(status|alarm|cmd/result|node/([^/]+)/(event|status))$")
ALARM_DEDUP = timedelta(seconds=60)
EVENT_DEDUP = timedelta(minutes=10)

SEVERITY = {
    "intrusion_fast": "critical", "intrusion_slow": "critical", "tamper": "critical",
    "supervision_lost": "critical", "jamming": "critical", "uid_mismatch": "critical",
    "gateway_offline": "critical",
    "auth_failures": "warning", "local_alarm": "warning", "node_jammed": "warning",
    "supervision_restored": "info", "jamming_cleared": "info", "gateway_online": "info", "tamper_closed": "info",
}


def parse_ts(text):
    dt = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _as_int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


class Ingest:
    def __init__(self, sessionmaker, notify=lambda kind, data: None):
        self.Session = sessionmaker
        self.notify = notify

    def handle(self, topic, payload):
        if len(payload) > MAX_PAYLOAD:
            log.warning("za duża wiadomość na %s: pominięta", topic)
            return
        m = TOPIC_RE.match(topic)
        if not m or not GW_RE.match(m.group(1)) or (m.group(3) is not None and not NODE_RE.match(m.group(3))):
            log.warning("nieznany temat %r: pominięty", topic)
            return
        try:
            body = json.loads(payload)
            if not isinstance(body, dict) or body.get("v") != 1:
                raise ValueError("brak v=1")
            gw, sub, node = m.group(1), m.group(2), m.group(3)
            with self.Session() as db:
                if sub == "status":
                    self.on_gw_status(db, gw, body)
                elif sub == "alarm":
                    self.on_gw_alarm(db, gw, body)
                elif sub == "cmd/result":
                    self.on_cmd_result(db, body)
                elif m.group(4) == "event":
                    self.on_event(db, gw, node, body)
                else:
                    self.on_node_status(db, gw, node, body)
                db.commit()
        except (ValueError, TypeError, KeyError) as e:
            log.warning("zła wiadomość na %s: %s", topic, e)

    # ------------------------------------------------------------------ alarmy
    def raise_alarm(self, db, kind, source, gw, node, detail, dedup=True):
        if dedup:
            recent = db.scalar(select(Alarm).where(
                Alarm.kind == kind, Alarm.gw == gw, Alarm.node == node, Alarm.acked_at.is_(None),
                Alarm.ts > utcnow() - ALARM_DEDUP))
            if recent is not None:
                return None
        a = Alarm(kind=kind, severity=SEVERITY.get(kind, "warning"), source=source, gw=gw, node=node,
                  detail=str(detail)[:512])
        db.add(a)
        db.flush()
        log.warning("ALARM %s %s/%s: %s", kind, gw, node, detail)
        self.notify("alarm", alarm_out(a))
        return a

    # ------------------------------------------------------------------ bramka
    def node_row(self, db, gw, node):
        row = db.scalar(select(Node).where(Node.gw == gw, Node.node == node))
        if row is None:
            row = Node(gw=gw, node=node, flags={}, status={})
            db.add(row)
        return row

    def on_gw_status(self, db, gw, b):
        row = db.get(Gateway, gw) or Gateway(gw=gw)
        db.add(row)
        state = b.get("state")
        if state not in ("online", "offline"):
            raise ValueError(f"zły stan bramki {state!r}")
        was = row.state
        row.state = state
        row.last_seen = utcnow()
        if state == "online":
            row.noise_floor_dbm = _as_int(b.get("noise_floor_dbm"))
            row.jamming = bool(b.get("jamming"))
            row.uptime_s = _as_int(b.get("uptime_s"))
            for n in b.get("nodes", [])[:256]:
                if isinstance(n, dict) and NODE_RE.match(str(n.get("node", ""))):
                    nr = self.node_row(db, gw, n["node"])
                    nr.name = str(n.get("name", ""))[:64]
                    nr.link = str(n.get("link", "unknown"))[:16]
            if was == "offline":
                self.raise_alarm(db, "gateway_online", "gateway", gw, None, "bramka znów w sieci", dedup=False)
        elif was != "offline":          # zachowany (retained) status przychodzi przy każdym połączeniu
            self.raise_alarm(db, "gateway_offline", "gateway", gw, None,
                             "bramka rozłączona (Last Will): brak nadzoru nad czujnikami", dedup=False)
            for nr in db.scalars(select(Node).where(Node.gw == gw)):
                nr.link = "unknown"
        db.flush()
        self.notify("gateway", gateway_out(row))

    def on_gw_alarm(self, db, gw, b):
        kind = str(b["kind"])
        if kind not in SEVERITY:
            raise ValueError(f"nieznany rodzaj alarmu {kind!r}")
        node = b.get("node")
        if node is not None and not NODE_RE.match(str(node)):
            raise ValueError("zły adres węzła")
        repeatable = kind in ("supervision_lost", "supervision_restored", "jamming", "jamming_cleared")
        self.raise_alarm(db, kind, "gateway", gw, node, b.get("detail", ""), dedup=not repeatable)
        if node and kind in ("supervision_lost", "supervision_restored"):
            nr = self.node_row(db, gw, node)
            nr.link = "lost" if kind == "supervision_lost" else "ok"
            db.flush()
            self.notify("node", node_out(nr))

    def on_cmd_result(self, db, b):
        cmd = db.get(Command, str(b["cmd_id"]))
        if cmd is None:
            raise ValueError("wynik nieznanej komendy")
        status = str(b["status"])
        if status not in ("done", "rejected", "failed"):
            raise ValueError(f"zły status {status!r}")
        cmd.status, cmd.detail = status, str(b.get("detail", ""))[:256]
        db.flush()
        self.notify("command", command_out(cmd))

    # ------------------------------------------------------------------ czujnik
    def on_node_status(self, db, gw, node, b):
        nr = self.node_row(db, gw, node)
        flags = b.get("flags") if isinstance(b.get("flags"), dict) else {}
        if flags.get("jammed") and not (nr.flags or {}).get("jammed"):
            self.raise_alarm(db, "node_jammed", "gateway", gw, node, "czujnik zgłasza zagłuszanie kanału")
        nr.link = str(b.get("link", nr.link))[:16]
        nr.armed_requested = b.get("armed_requested") if isinstance(b.get("armed_requested"), bool) else None
        nr.flags = {k: bool(v) for k, v in flags.items()}
        nr.status = {k: _as_int(b.get(k)) for k in ("rssi_up_dbm", "rssi_down_dbm", "noise_floor_dbm",
                                                     "pulse_total", "pending", "uptime_s", "session_age_s")}
        nr.last_seen = utcnow()
        db.flush()
        self.notify("node", node_out(nr))

    def on_event(self, db, gw, node, b):
        event_id = _as_int(b["event_id"])
        kind = b["kind"]
        if event_id is None or not 0 < event_id <= 0xFFFF or kind not in ("pulses", "tamper"):
            raise ValueError("złe zdarzenie")
        ts = parse_ts(b["ts"])
        dup = db.scalar(select(Event).where(Event.gw == gw, Event.node == node, Event.event_id == event_id,
                                            Event.ts > ts - EVENT_DEDUP))
        if dup is not None:
            log.info("zdarzenie %s/%s/%d już zapisane: pominięte", gw, node, event_id)
            return
        flags = {k: bool(v) for k, v in (b.get("flags") or {}).items()}
        ev = Event(gw=gw, node=node, event_id=event_id, kind=kind, ts=ts, via_poll=bool(b.get("via_poll")),
                   rssi_dbm=_as_int(b.get("rssi_dbm")), flags=flags, pulses=[])
        nr = self.node_row(db, gw, node)
        nr.flags, nr.last_seen = flags, utcnow()

        if kind == "pulses":
            pulses = [parse_ts(p) for p in b["pulses"][:6]]
            ev.pulses = [p.isoformat() for p in pulses]
            history = []
            since = ts - timedelta(seconds=analysis.HISTORY_S)
            for old in db.scalars(select(Event).where(Event.node == node, Event.gw == gw, Event.kind == "pulses",
                                                      Event.ts > since)):
                history += [parse_ts(p).timestamp() for p in old.pulses]
            v = analysis.analyze(history, [p.timestamp() for p in pulses], armed=flags.get("armed", True))
            ev.verdict = v.kind or "ok"
            if v.alarm:
                self.raise_alarm(db, v.kind, "analysis", gw, node, v.detail)
            if flags.get("local_alarm") and flags.get("armed"):
                self.raise_alarm(db, "local_alarm", "gateway", gw, node, "czujnik podniósł alarm lokalny")
        else:
            ev.opened = bool(b.get("opened"))
            ev.verdict = "tamper" if ev.opened else "tamper_closed"
            self.raise_alarm(db, ev.verdict, "analysis", gw, node,
                             "otwarcie obudowy czujnika" if ev.opened else "obudowa zamknięta", dedup=False)
        db.add(ev)
        db.flush()
        self.notify("event", event_out(ev))
        self.notify("node", node_out(nr))
