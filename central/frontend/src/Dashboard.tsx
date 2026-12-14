import { useCallback, useEffect, useState } from "react";
import { api, ApiError, connectLive, LiveMessage } from "./api";
import { ACTION_LABEL, ALARM_LABEL, LINK_LABEL, dateTime, dbm, duration, time } from "./format";
import type { Alarm, Command, Gateway, Overview, RgEvent, SensorNode } from "./types";

const nodeKey = (n: { gw: string; node: string }) => `${n.gw}/${n.node}`;

function upsert<T>(list: T[], item: T, key: (x: T) => string | number, limit = 200): T[] {
  const k = key(item);
  const i = list.findIndex((x) => key(x) === k);
  if (i >= 0) {
    const copy = list.slice();
    copy[i] = item;
    return copy;
  }
  return [item, ...list].slice(0, limit);
}

interface Props {
  user: string;
  onLogout: () => void;
  onSessionExpired: () => void;
}

export default function Dashboard({ user, onLogout, onSessionExpired }: Props) {
  const [gateways, setGateways] = useState<Gateway[]>([]);
  const [nodes, setNodes] = useState<SensorNode[]>([]);
  const [alarms, setAlarms] = useState<Alarm[]>([]);
  const [events, setEvents] = useState<RgEvent[]>([]);
  const [commands, setCommands] = useState<Command[]>([]);
  const [live, setLive] = useState(false);
  const [error, setError] = useState("");

  const handleError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onSessionExpired();
      else setError(e instanceof Error ? e.message : String(e));
    },
    [onSessionExpired],
  );

  const refresh = useCallback(async () => {
    try {
      const [ov, ev, cmd] = await Promise.all([
        api.get<Overview>("/api/overview"),
        api.get<RgEvent[]>("/api/events?limit=100"),
        api.get<Command[]>("/api/commands?limit=30"),
      ]);
      setGateways(ov.gateways);
      setNodes(ov.nodes);
      setAlarms(ov.alarms);
      setEvents(ev);
      setCommands(cmd);
      setError("");
    } catch (e) {
      handleError(e);
    }
  }, [handleError]);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, 30000);
    const stop = connectLive((m: LiveMessage) => {
      switch (m.type) {
        case "gateway":
          setGateways((l) => upsert(l, m.data as Gateway, (g) => g.gw));
          break;
        case "node":
          setNodes((l) => upsert(l, m.data as SensorNode, nodeKey).sort((a, b) => nodeKey(a).localeCompare(nodeKey(b))));
          break;
        case "event":
          setEvents((l) => upsert(l, m.data as RgEvent, (e) => e.id));
          break;
        case "alarm": {
          const a = m.data as Alarm;
          setAlarms((l) => (a.acked_at ? l.filter((x) => x.id !== a.id) : upsert(l, a, (x) => x.id)));
          break;
        }
        case "alarms_acked":
          setAlarms([]);
          break;
        case "command":
          setCommands((l) => upsert(l, m.data as Command, (c) => c.cmd_id, 30));
          break;
      }
    }, setLive);
    return () => {
      window.clearInterval(timer);
      stop();
    };
  }, [refresh]);

  async function command(n: SensorNode, action: string) {
    if (action === "rekey" && !confirm(`Wymusić nową sesję (nowy klucz) dla ${n.name || n.node}?`)) return;
    try {
      const c = await api.post<Command>(`/api/nodes/${n.gw}/${n.node}/commands`, { action, arg: action === "identify" ? 10 : 0 });
      setCommands((l) => upsert(l, c, (x) => x.cmd_id, 30));
    } catch (e) {
      handleError(e);
    }
  }

  async function ack(a: Alarm) {
    try {
      await api.post(`/api/alarms/${a.id}/ack`);
      setAlarms((l) => l.filter((x) => x.id !== a.id));
    } catch (e) {
      handleError(e);
    }
  }

  async function ackAll() {
    try {
      await api.post("/api/alarms/ack-all");
      setAlarms([]);
    } catch (e) {
      handleError(e);
    }
  }

  const critical = alarms.filter((a) => a.severity === "critical").length;

  return (
    <div className="page">
      <header>
        <div className="brand">
          <strong>Roller Guard</strong> <span className="muted">centrala</span>
        </div>
        <div className="gateways">
          {gateways.length === 0 && <span className="pill">brak bramek</span>}
          {gateways.map((g) => (
            <span key={g.gw} className={`pill ${g.state === "online" ? (g.jamming ? "bad" : "good") : "bad"}`}
              title={`ostatnio: ${dateTime(g.last_seen)}`}>
              {g.gw}: {g.state === "online" ? "online" : "OFFLINE"}
              {g.jamming && " · ZAGŁUSZANIE"}
              {g.noise_floor_dbm !== null && ` · tło ${g.noise_floor_dbm} dBm`}
            </span>
          ))}
        </div>
        <div className="user">
          <span className={`dot ${live ? "good" : "bad"}`} title={live ? "na żywo" : "brak połączenia na żywo"} />
          {user}
          <button onClick={onLogout}>Wyloguj</button>
        </div>
      </header>

      {error && <div className="error banner">{error}</div>}
      <div className={`banner ${critical ? "alarm" : alarms.length ? "warn" : "calm"}`}>
        {critical
          ? `${critical} ALARM${critical > 1 ? "Y" : ""} KRYTYCZN${critical > 1 ? "E" : "Y"}`
          : alarms.length
            ? `${alarms.length} ostrzeżeń do potwierdzenia`
            : "Brak aktywnych alarmów"}
      </div>

      <main>
        <section>
          <h2>Czujniki</h2>
          {nodes.length === 0 && <p className="muted">Brak danych z bramki.</p>}
          {nodes.map((n) => (
            <NodeCard key={nodeKey(n)} n={n} onCommand={(a) => command(n, a)} />
          ))}
          <h2>Komendy</h2>
          <table>
            <thead>
              <tr><th>czas</th><th>czujnik</th><th>akcja</th><th>kto</th><th>wynik</th></tr>
            </thead>
            <tbody>
              {commands.map((c) => (
                <tr key={c.cmd_id}>
                  <td>{time(c.issued_at)}</td>
                  <td>{c.node}</td>
                  <td>{ACTION_LABEL[c.action] ?? c.action}</td>
                  <td>{c.issued_by}</td>
                  <td className={`status-${c.status}`} title={c.detail}>{c.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section>
          <div className="row">
            <h2>Alarmy aktywne</h2>
            {alarms.length > 1 && <button onClick={ackAll}>Potwierdź wszystkie</button>}
          </div>
          {alarms.length === 0 && <p className="muted">Brak.</p>}
          {alarms.map((a) => (
            <div key={a.id} className={`alarm ${a.severity}`}>
              <div>
                <strong>{ALARM_LABEL[a.kind] ?? a.kind}</strong>
                <div className="muted small">
                  {dateTime(a.ts)} · {a.gw}
                  {a.node && `/${a.node}`} · {a.detail}
                </div>
              </div>
              <button onClick={() => ack(a)}>Potwierdź</button>
            </div>
          ))}

          <h2>Zdarzenia</h2>
          <table>
            <thead>
              <tr><th>czas</th><th>czujnik</th><th>zdarzenie</th><th>analiza</th><th>RSSI</th></tr>
            </thead>
            <tbody>
              {events.map((e) => (
                <tr key={e.id} className={e.verdict.startsWith("intrusion") || e.verdict === "tamper" ? "hot" : ""}>
                  <td>{time(e.pulses[0] ?? e.ts)}</td>
                  <td>{e.node}</td>
                  <td>
                    {e.kind === "pulses"
                      ? `${e.pulses.length} imp.` + (e.pulses.length > 1 ? ` (${gaps(e.pulses)})` : "")
                      : e.opened ? "obudowa OTWARTA" : "obudowa zamknięta"}
                    {e.via_poll && <span className="tag" title="dostarczone w odpowiedzi na odpytanie (np. po zagłuszaniu)">poll</span>}
                  </td>
                  <td>{verdictLabel(e.verdict)}</td>
                  <td>{dbm(e.rssi_dbm)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}

function gaps(pulses: string[]): string {
  const t = pulses.map((p) => new Date(p).getTime());
  return t.slice(1).map((x, i) => `${x - t[i]} ms`).join(", ");
}

function verdictLabel(v: string): string {
  return { ok: "bez alarmu", intrusion_fast: "WŁAMANIE (szybkie)", intrusion_slow: "WŁAMANIE (powolne)",
    tamper: "SABOTAŻ", tamper_closed: "-" }[v] ?? v;
}

function NodeCard({ n, onCommand }: { n: SensorNode; onCommand: (action: string) => void }) {
  const f = n.flags;
  const s = n.status;
  const armedMismatch = n.armed_requested !== null && f.armed !== undefined && n.armed_requested !== f.armed;
  return (
    <div className={`card node link-${n.link}`}>
      <div className="row">
        <div>
          <strong>{n.name || "czujnik"}</strong> <span className="muted">0x{n.node} · {n.gw}</span>
        </div>
        <span className={`pill ${n.link === "ok" ? "good" : n.link === "lost" ? "bad" : ""}`}>
          {LINK_LABEL[n.link] ?? n.link}
        </span>
      </div>
      <div className="chips">
        <span className={`chip ${f.armed ? "on" : ""}`}>{f.armed ? "uzbrojony" : "rozbrojony"}</span>
        {armedMismatch && <span className="chip warn">synchronizacja stanu…</span>}
        {f.local_alarm && <span className="chip bad">alarm lokalny</span>}
        {f.tamper && <span className="chip bad">obudowa otwarta</span>}
        {f.jammed && <span className="chip bad">zagłuszanie</span>}
        {f.pending && <span className="chip warn">zaległe zdarzenia</span>}
      </div>
      <dl>
        <dt>RSSI do bramki</dt><dd>{dbm(s.rssi_up_dbm)}</dd>
        <dt>RSSI do czujnika</dt><dd>{dbm(s.rssi_down_dbm)}</dd>
        <dt>tło przy czujniku</dt><dd>{dbm(s.noise_floor_dbm)}</dd>
        <dt>impulsy od startu</dt><dd>{s.pulse_total ?? "-"}</dd>
        <dt>czas pracy</dt><dd>{duration(s.uptime_s)}</dd>
        <dt>wiek sesji</dt><dd>{duration(s.session_age_s)}</dd>
        <dt>ostatnio</dt><dd>{time(n.last_seen)}</dd>
      </dl>
      <div className="actions">
        <button className="primary" onClick={() => onCommand("arm")} disabled={f.armed === true}>Uzbrój</button>
        <button onClick={() => onCommand("disarm")} disabled={f.armed === false}>Rozbrój</button>
        <button onClick={() => onCommand("identify")}>Identyfikuj</button>
        <button onClick={() => onCommand("rekey")}>Nowy klucz</button>
      </div>
    </div>
  );
}
