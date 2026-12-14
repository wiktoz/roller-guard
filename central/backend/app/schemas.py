"""Zamiana wierszy bazy na JSON dla API i WebSocket. Czas zawsze ISO 8601 UTC."""
from datetime import timezone


def iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:                   # SQLite oddaje czas bez strefy; zapisujemy zawsze UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def gateway_out(g):
    return {"gw": g.gw, "state": g.state, "noise_floor_dbm": g.noise_floor_dbm, "jamming": g.jamming,
            "uptime_s": g.uptime_s, "last_seen": iso(g.last_seen)}


def node_out(n):
    return {"gw": n.gw, "node": n.node, "name": n.name, "link": n.link, "armed_requested": n.armed_requested,
            "flags": n.flags or {}, "status": n.status or {}, "last_seen": iso(n.last_seen)}


def event_out(e):
    return {"id": e.id, "gw": e.gw, "node": e.node, "event_id": e.event_id, "kind": e.kind, "ts": iso(e.ts),
            "pulses": e.pulses or [], "opened": e.opened, "via_poll": e.via_poll, "rssi_dbm": e.rssi_dbm,
            "flags": e.flags or {}, "verdict": e.verdict}


def alarm_out(a):
    return {"id": a.id, "ts": iso(a.ts), "kind": a.kind, "severity": a.severity, "source": a.source, "gw": a.gw,
            "node": a.node, "detail": a.detail, "acked_at": iso(a.acked_at), "acked_by": a.acked_by}


def command_out(c):
    return {"cmd_id": c.cmd_id, "gw": c.gw, "node": c.node, "action": c.action, "arg": c.arg,
            "issued_at": iso(c.issued_at), "issued_by": c.issued_by, "status": c.status, "detail": c.detail}
