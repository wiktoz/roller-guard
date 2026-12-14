"""Backend: analiza impulsów, przyjmowanie wiadomości MQTT, logowanie i API."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app import analysis
from app.config import Settings
from app.main import create_app

GW = "gw-01"


def iso(dt):
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


@pytest.fixture
def app(tmp_path):
    s = Settings(database_url=f"sqlite:///{tmp_path}/t.db", cookie_secure=False)
    return create_app(s, users={"admin": PasswordHasher().hash("tajne-haslo")}, mqtt=False)


@pytest.fixture
def client(app):
    c = TestClient(app)
    assert c.post("/api/login", json={"username": "admin", "password": "tajne-haslo"}).status_code == 200
    return c


def mqtt(app, sub, body):
    app.state.ingest.handle(f"rg/v1/gw/{GW}/{sub}", json.dumps({"v": 1, **body}).encode())


def pulses_event(app, event_id, t0, deltas_ms, armed=True, local_alarm=False):
    times = [t0]
    for d in deltas_ms:
        times.append(times[-1] + timedelta(milliseconds=d))
    mqtt(app, "node/0001/event", {"ts": iso(times[-1]), "event_id": event_id, "kind": "pulses",
                                   "pulses": [iso(t) for t in times], "deltas_ms": deltas_ms, "via_poll": False,
                                   "rssi_dbm": -60, "flags": {"armed": armed, "local_alarm": local_alarm}})


def kinds(client):
    return [a["kind"] for a in client.get("/api/alarms").json()]


# ---------------------------------------------------------------- analiza
def test_single_pulse_is_not_alarm():
    assert not analysis.analyze([], [100.0], armed=True).alarm


def test_fast_pulses_across_events():
    assert analysis.analyze([100.0, 100.5], [101.2], armed=True).kind == "intrusion_fast"


def test_slow_lifting_evades_local_rule_but_not_central():
    history = [100.0 + 8 * i for i in range(5)]           # impuls co 8 s: lokalna reguła 3/2 s milczy
    assert analysis.analyze(history, [140.0], armed=True).kind == "intrusion_slow"


def test_disarmed_gives_no_alarm():
    assert not analysis.analyze([100.0, 100.5], [101.0], armed=False).alarm


# ---------------------------------------------------------------- MQTT -> baza -> API
def test_requires_login(app):
    c = TestClient(app)
    assert c.get("/api/overview").status_code == 401
    assert c.post("/api/nodes/gw-01/0001/commands", json={"action": "disarm"}).status_code == 401


def test_login_rate_limit(app):
    c = TestClient(app)
    for _ in range(5):
        assert c.post("/api/login", json={"username": "admin", "password": "zle"}).status_code == 401
    assert c.post("/api/login", json={"username": "admin", "password": "tajne-haslo"}).status_code == 429


def test_logout_invalidates_session(client):
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/me").status_code == 401


def test_event_flow_and_dedup(app, client):
    now = datetime.now(timezone.utc)
    pulses_event(app, 7, now, [150, 140], local_alarm=True)
    pulses_event(app, 7, now, [150, 140], local_alarm=True)              # powtórka: pomijana
    ev = client.get("/api/events").json()
    assert len(ev) == 1 and ev[0]["verdict"] == "intrusion_fast" and len(ev[0]["pulses"]) == 3
    assert sorted(kinds(client)) == ["intrusion_fast", "local_alarm"]


def test_slow_intrusion_from_separate_events(app, client):
    t = datetime.now(timezone.utc)
    for i in range(6):
        pulses_event(app, 100 + i, t + timedelta(seconds=8 * i), [])
    assert kinds(client) == ["intrusion_slow"]


def test_gateway_alarms_and_lwt(app, client):
    mqtt(app, "status", {"state": "online", "ts": iso(datetime.now(timezone.utc)), "uptime_s": 5,
                         "noise_floor_dbm": -110, "jamming": False,
                         "nodes": [{"node": "0001", "name": "okno", "link": "ok"}]})
    mqtt(app, "alarm", {"ts": "x", "kind": "supervision_lost", "node": "0001", "detail": "3 odpytania"})
    mqtt(app, "status", {"state": "offline"})
    mqtt(app, "status", {"state": "offline"})                           # retained po ponownym połączeniu
    ov = client.get("/api/overview").json()
    assert [a["kind"] for a in ov["alarms"]].count("gateway_offline") == 1
    assert ov["gateways"][0]["state"] == "offline"
    assert {"supervision_lost", "gateway_offline"} <= {a["kind"] for a in ov["alarms"]}


def test_tamper_and_ack(app, client):
    mqtt(app, "node/0001/event", {"ts": iso(datetime.now(timezone.utc)), "event_id": 9, "kind": "tamper",
                                   "opened": True, "flags": {"armed": True, "tamper": True}})
    alarm = client.get("/api/alarms?active=true").json()[0]
    assert alarm["kind"] == "tamper" and alarm["severity"] == "critical"
    assert client.post(f"/api/alarms/{alarm['id']}/ack").json()["acked_by"] == "admin"
    assert client.get("/api/alarms?active=true").json() == []


@pytest.mark.parametrize("topic, body", [
    ("rg/v1/gw/gw-01/node/zzzz/event", b'{"v":1}'),
    ("rg/v1/gw/../status", b'{"v":1,"state":"online"}'),
    ("rg/v1/gw/gw-01/alarm", b'{"v":1,"kind":"rm -rf"}'),
    ("rg/v1/gw/gw-01/status", b"not json"),
    ("rg/v1/gw/gw-01/node/0001/event", b'{"v":1,"event_id":0,"kind":"pulses"}'),
    ("rg/v1/gw/gw-01/status", b"x" * 10000),
])
def test_garbage_from_mqtt_is_ignored(app, client, topic, body):
    app.state.ingest.handle(topic, body)
    assert client.get("/api/alarms").json() == [] and client.get("/api/events").json() == []


def test_command_without_broker_is_recorded_as_failed(app, client):
    mqtt(app, "node/0001/status", {"ts": "x", "link": "ok", "flags": {"armed": True}})
    r = client.post("/api/nodes/gw-01/0001/commands", json={"action": "disarm"}).json()
    assert r["status"] == "failed" and r["issued_by"] == "admin"
    assert client.post("/api/nodes/gw-01/0001/commands", json={"action": "format"}).status_code == 422
    assert client.post("/api/nodes/gw-01/9999/commands", json={"action": "arm"}).status_code == 404
