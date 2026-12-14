"""API centrali: REST + WebSocket pod /api. Przed backendem stoi Caddy (HTTPS, nagłówki bezpieczeństwa).

    uv run uvicorn app.main:app            # zmienne środowiskowe: app/config.py
"""
import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import select

from .auth import COOKIE, Auth, load_users
from .config import Settings
from .hub import Hub
from .ingest import GW_RE, NODE_RE, Ingest
from .models import Alarm, Command, Event, Gateway, Node, make_db, utcnow
from .schemas import alarm_out, command_out, event_out, gateway_out, iso, node_out

log = logging.getLogger("rg.api")

ACTIONS = ("arm", "disarm", "identify", "rekey")


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class CommandIn(BaseModel):
    action: str = Field(pattern="^(" + "|".join(ACTIONS) + ")$")
    arg: int = Field(default=0, ge=0, le=255)


def create_app(settings=None, users=None, mqtt=True):
    settings = settings or Settings.from_env()
    Session = make_db(settings.database_url)
    hub = Hub()
    ingest = Ingest(Session, hub.publish)
    auth = Auth(users if users is not None else load_users(settings.users_file), Session, settings.session_hours)
    state = {"mqtt": None}

    @asynccontextmanager
    async def lifespan(app):
        hub.loop = asyncio.get_running_loop()
        if mqtt and settings.mqtt_host:
            from .mqtt import BackendMqtt
            state["mqtt"] = BackendMqtt(settings, ingest)
        yield
        if state["mqtt"]:
            state["mqtt"].close()

    app = FastAPI(title="Roller Guard", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ingest, app.state.hub, app.state.auth, app.state.Session = ingest, hub, auth, Session

    def client_ip(request):
        fwd = request.headers.get(settings.trusted_proxy_header)
        return (fwd.split(",")[0].strip() if fwd else None) or (request.client.host if request.client else "?")

    def user(request: Request):
        u = auth.user_for(request.cookies.get(COOKIE))
        if u is None:
            raise HTTPException(401, "wymagane logowanie")
        return u

    # ------------------------------------------------------------------ logowanie
    @app.post("/api/login")
    def login(body: LoginIn, request: Request, response: Response):
        ip = client_ip(request)
        if auth.blocked(ip):
            raise HTTPException(429, "za dużo nieudanych prób, spróbuj za kilka minut")
        token = auth.login(ip, body.username, body.password)
        if token is None:
            log.warning("nieudane logowanie %r z %s", body.username, ip)
            raise HTTPException(401, "zły login lub hasło")
        log.info("logowanie %s z %s", body.username, ip)
        response.set_cookie(COOKIE, token, httponly=True, secure=settings.cookie_secure, samesite="strict",
                            max_age=settings.session_hours * 3600, path="/")
        return {"user": body.username}

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        auth.logout(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/me")
    def me(u: str = Depends(user)):
        return {"user": u}

    # ------------------------------------------------------------------ odczyt
    @app.get("/api/overview")
    def overview(u: str = Depends(user)):
        with Session() as db:
            return {
                "gateways": [gateway_out(g) for g in db.scalars(select(Gateway).order_by(Gateway.gw))],
                "nodes": [node_out(n) for n in db.scalars(select(Node).order_by(Node.gw, Node.node))],
                "alarms": [alarm_out(a) for a in db.scalars(
                    select(Alarm).where(Alarm.acked_at.is_(None)).order_by(Alarm.ts.desc()).limit(100))],
                "server_time": iso(utcnow()),
            }

    @app.get("/api/events")
    def events(node: str | None = None, limit: int = 100, u: str = Depends(user)):
        q = select(Event).order_by(Event.ts.desc()).limit(max(1, min(limit, 500)))
        if node:
            q = q.where(Event.node == node.upper())
        with Session() as db:
            return [event_out(e) for e in db.scalars(q)]

    @app.get("/api/alarms")
    def alarms(active: bool = False, limit: int = 200, u: str = Depends(user)):
        q = select(Alarm).order_by(Alarm.ts.desc()).limit(max(1, min(limit, 1000)))
        if active:
            q = q.where(Alarm.acked_at.is_(None))
        with Session() as db:
            return [alarm_out(a) for a in db.scalars(q)]

    @app.get("/api/commands")
    def commands(limit: int = 50, u: str = Depends(user)):
        with Session() as db:
            q = select(Command).order_by(Command.issued_at.desc()).limit(max(1, min(limit, 500)))
            return [command_out(c) for c in db.scalars(q)]

    # ------------------------------------------------------------------ akcje
    @app.post("/api/alarms/{alarm_id}/ack")
    def ack_alarm(alarm_id: int, u: str = Depends(user)):
        with Session() as db:
            a = db.get(Alarm, alarm_id)
            if a is None:
                raise HTTPException(404, "nie ma takiego alarmu")
            if a.acked_at is None:
                a.acked_at, a.acked_by = utcnow(), u
                db.commit()
                log.info("alarm %d (%s) potwierdzony przez %s", a.id, a.kind, u)
                hub.publish("alarm", alarm_out(a))
            return alarm_out(a)

    @app.post("/api/alarms/ack-all")
    def ack_all(u: str = Depends(user)):
        with Session() as db:
            rows = list(db.scalars(select(Alarm).where(Alarm.acked_at.is_(None))))
            for a in rows:
                a.acked_at, a.acked_by = utcnow(), u
            db.commit()
        hub.publish("alarms_acked", {"count": len(rows)})
        return {"acked": len(rows)}

    @app.post("/api/nodes/{gw}/{node}/commands")
    def send_command(gw: str, node: str, body: CommandIn, u: str = Depends(user)):
        node = node.upper()
        if not GW_RE.match(gw) or not NODE_RE.match(node):
            raise HTTPException(400, "zły identyfikator")
        client = state["mqtt"]
        cmd_id = uuid.uuid4().hex
        issued = utcnow()
        with Session() as db:
            if db.scalar(select(Node).where(Node.gw == gw, Node.node == node)) is None:
                raise HTTPException(404, "nieznany czujnik")
            cmd = Command(cmd_id=cmd_id, gw=gw, node=node, action=body.action, arg=body.arg, issued_at=issued,
                          issued_by=u)
            payload = {"v": 1, "cmd_id": cmd_id, "node": node, "action": body.action, "arg": body.arg,
                       "issued_at": iso(issued)}
            if client is None or not client.send_command(gw, payload):
                cmd.status, cmd.detail = "failed", "brak połączenia z brokerem MQTT"
            db.add(cmd)
            db.commit()
            log.info("komenda %s -> %s/%s przez %s (%s)", body.action, gw, node, u, cmd.status)
            out = command_out(cmd)
        hub.publish("command", out)
        return out

    # ------------------------------------------------------------------ na żywo
    @app.websocket("/api/ws")
    async def ws(websocket: WebSocket):
        if auth.user_for(websocket.cookies.get(COOKIE)) is None:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        await hub.attach(websocket)
        try:
            while True:
                await websocket.receive_text()          # klient nic nie wysyła; czekamy na rozłączenie
        except WebSocketDisconnect:
            pass
        finally:
            hub.detach(websocket)

    @app.get("/api/health")
    def health():
        return {"ok": True, "mqtt": state["mqtt"] is not None}

    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")


def __getattr__(name):                  # `uvicorn app.main:app` buduje aplikację dopiero przy starcie
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
