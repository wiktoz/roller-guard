import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, connectLive, LiveMessage } from "./api";
import {
  ACTION_LABEL,
  ALARM_LABEL,
  COMMAND_STATUS,
  LINK_LABEL,
  dateTime,
  dbm,
  duration,
  plural,
  time,
} from "./format";
import {
  BellIcon,
  BlindIcon,
  CheckIcon,
  GatewayIcon,
  KeyIcon,
  LocateIcon,
  LockIcon,
  LogoutIcon,
  PulseIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  TerminalIcon,
  UnlockIcon,
} from "./icons";
import { Brand, Button, Empty, IconTile, Pill, SectionHeader, Table, card, cx, td, type PillTone } from "./ui";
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

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-brand-200/70 bg-white/85 backdrop-blur">
        <div className="mx-auto flex min-h-16 max-w-7xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2 sm:px-6">
          <Brand sub="centrala" />
          <div className="hidden h-7 w-px bg-brand-200 md:block" />
          <div className="order-last flex w-full flex-wrap items-center gap-2 md:order-none md:w-auto md:min-w-0 md:flex-1">
            {gateways.length === 0 && <Pill>brak bramek</Pill>}
            {gateways.map((g) => (
              <GatewayChip key={g.gw} g={g} />
            ))}
          </div>
          <LiveIndicator live={live} />
          <div className="ml-auto flex items-center gap-1 md:ml-0">
            <div className="flex items-center gap-2 rounded-full bg-brand-50 py-1 pr-3 pl-1 ring-1 ring-brand-200">
              <span className="grid size-6 place-items-center rounded-full bg-brand-600 text-[11px] font-bold text-white uppercase">
                {user.slice(0, 1)}
              </span>
              <span className="text-sm font-medium">{user}</span>
            </div>
            <Button variant="ghost" size="sm" onClick={onLogout} title="Wyloguj">
              <LogoutIcon />
              <span className="hidden sm:inline">Wyloguj</span>
            </Button>
          </div>
        </div>
      </header>

      {error && (
        <div className="border-b border-danger-200 bg-danger-50">
          <div className="mx-auto flex max-w-7xl items-center gap-2 px-4 py-2.5 text-sm font-medium text-danger-700 sm:px-6">
            <ShieldAlertIcon className="size-4 shrink-0" />
            {error}
          </div>
        </div>
      )}

      <div className="mx-auto max-w-7xl space-y-8 px-4 py-6 sm:px-6">
        <StatusOverview alarms={alarms} nodes={nodes} gateways={gateways} live={live} />

        <main className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(340px,1fr)_minmax(420px,1.4fr)]">
          <div className="min-w-0 space-y-8">
            <section>
              <SectionHeader icon={<BlindIcon />} title="Czujniki" count={nodes.length} hint="sieć radiowa 868 MHz" />
              {nodes.length === 0 ? (
                <Empty icon={<BlindIcon />}>Brak danych z bramki.</Empty>
              ) : (
                <div className="space-y-3">
                  {nodes.map((n) => (
                    <NodeCard key={nodeKey(n)} n={n} onCommand={(a) => command(n, a)} />
                  ))}
                </div>
              )}
            </section>

            <section>
              <SectionHeader icon={<TerminalIcon />} title="Komendy" hint="ostatnie 30" />
              <Table head={["Czas", "Czujnik", "Akcja", "Kto", "Wynik"]} empty={commands.length === 0 && "Brak wysłanych komend."}>
                {commands.map((c) => (
                  <tr key={c.cmd_id} className="transition-colors hover:bg-brand-50/60">
                    <td className={cx(td, "text-muted")}>{time(c.issued_at)}</td>
                    <td className={cx(td, "font-mono text-xs")}>0x{c.node}</td>
                    <td className={cx(td, "font-medium")}>{ACTION_LABEL[c.action] ?? c.action}</td>
                    <td className={cx(td, "text-muted")}>{c.issued_by}</td>
                    <td className={td}>
                      <Pill tone={COMMAND_TONE[c.status] ?? "neutral"} title={c.detail}>
                        {COMMAND_STATUS[c.status] ?? c.status}
                      </Pill>
                    </td>
                  </tr>
                ))}
              </Table>
            </section>
          </div>

          <div className="min-w-0 space-y-8">
            <section>
              <SectionHeader
                icon={<BellIcon />}
                title="Alarmy aktywne"
                count={alarms.length}
                hint={
                  alarms.length > 1 && (
                    <Button size="sm" onClick={ackAll}>
                      <CheckIcon />
                      Potwierdź wszystkie
                    </Button>
                  )
                }
              />
              {alarms.length === 0 ? (
                <Empty icon={<ShieldCheckIcon />}>Brak aktywnych alarmów.</Empty>
              ) : (
                <div className="space-y-2">
                  {alarms.map((a) => (
                    <AlarmRow key={a.id} a={a} onAck={() => ack(a)} />
                  ))}
                </div>
              )}
            </section>

            <section>
              <SectionHeader icon={<PulseIcon />} title="Zdarzenia" hint="ostatnie 100" />
              <Table head={["Czas", "Czujnik", "Zdarzenie", "Analiza", "RSSI"]} empty={events.length === 0 && "Brak zdarzeń."}>
                {events.map((e) => {
                  const hot = e.verdict.startsWith("intrusion") || e.verdict === "tamper";
                  return (
                    <tr key={e.id} className={hot ? "bg-danger-50 text-danger-700" : "transition-colors hover:bg-brand-50/60"}>
                      <td className={cx(td, !hot && "text-muted")}>{time(e.pulses[0] ?? e.ts)}</td>
                      <td className={cx(td, "font-mono text-xs")}>0x{e.node}</td>
                      <td className={cx(td, "font-medium")}>
                        {e.kind === "pulses"
                          ? `${e.pulses.length} imp.` + (e.pulses.length > 1 ? ` (${gaps(e.pulses)})` : "")
                          : e.opened
                            ? "obudowa OTWARTA"
                            : "obudowa zamknięta"}
                        {e.via_poll && (
                          <Pill
                            tone="warn"
                            className="ml-2 px-1.5 py-0.5 text-[10px]"
                            title="dostarczone w odpowiedzi na odpytanie (np. po zagłuszaniu)"
                          >
                            poll
                          </Pill>
                        )}
                      </td>
                      <td className={td}>
                        {hot ? (
                          <Pill tone="dangerSolid">{verdictLabel(e.verdict)}</Pill>
                        ) : (
                          <span className="text-muted">{verdictLabel(e.verdict)}</span>
                        )}
                      </td>
                      <td className={td}>
                        <span className="inline-flex items-center gap-2">
                          <SignalBars dbm={e.rssi_dbm} />
                          {dbm(e.rssi_dbm)}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </Table>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}

const COMMAND_TONE: Record<string, PillTone> = { done: "brand", sent: "warn", rejected: "danger", failed: "danger" };

function gaps(pulses: string[]): string {
  const t = pulses.map((p) => new Date(p).getTime());
  return t.slice(1).map((x, i) => `${x - t[i]} ms`).join(", ");
}

function verdictLabel(v: string): string {
  return { ok: "bez alarmu", intrusion_fast: "WŁAMANIE (szybkie)", intrusion_slow: "WŁAMANIE (powolne)",
    tamper: "SABOTAŻ", tamper_closed: "-" }[v] ?? v;
}

// ------------------------------------------------------------------------------------------ nagłówek

function GatewayChip({ g }: { g: Gateway }) {
  const online = g.state === "online";
  const bad = !online || g.jamming;
  return (
    <span
      title={`ostatnio: ${dateTime(g.last_seen)}`}
      className={cx(
        "inline-flex items-center gap-2 rounded-full py-1 pr-3 pl-1 text-xs font-medium whitespace-nowrap ring-1 ring-inset",
        bad ? "bg-danger-50 text-danger-700 ring-danger-200" : "bg-white text-ink ring-brand-200",
      )}
    >
      <span className={cx("grid size-6 place-items-center rounded-full", bad ? "bg-danger-100" : "bg-brand-100 text-brand-600")}>
        <GatewayIcon className="size-3.5" />
      </span>
      <span className="font-semibold">{g.gw}</span>
      <span className={cx("size-1.5 rounded-full", online ? "bg-brand-500" : "bg-danger-600")} />
      {online ? "online" : "OFFLINE"}
      {g.jamming && <span className="font-bold">· ZAGŁUSZANIE</span>}
      {g.noise_floor_dbm !== null && <span className={bad ? "" : "text-muted"}>· tło {g.noise_floor_dbm} dBm</span>}
    </span>
  );
}

function LiveIndicator({ live }: { live: boolean }) {
  return (
    <span
      className="hidden items-center gap-2 text-xs font-medium text-muted sm:flex"
      title={live ? "dane na żywo (WebSocket)" : "brak połączenia na żywo, odświeżanie co 30 s"}
    >
      <span className="relative flex size-2.5">
        {live && <span className="absolute inline-flex size-full animate-ping rounded-full bg-brand-500 opacity-60" />}
        <span className={cx("relative inline-flex size-2.5 rounded-full", live ? "bg-brand-600" : "bg-danger-600")} />
      </span>
      {live ? "na żywo" : "bez podglądu na żywo"}
    </span>
  );
}

// ------------------------------------------------------------------------------------------ stan systemu

function StatusOverview(props: { alarms: Alarm[]; nodes: SensorNode[]; gateways: Gateway[]; live: boolean }) {
  const { alarms, nodes, gateways, live } = props;
  const critical = alarms.filter((a) => a.severity === "critical").length;
  const state = critical ? "alarm" : alarms.length ? "warn" : "calm";

  const title = critical
    ? `${critical} ${plural(critical, "alarm krytyczny", "alarmy krytyczne", "alarmów krytycznych")}`
    : alarms.length
      ? `${alarms.length} ${plural(alarms.length, "ostrzeżenie", "ostrzeżenia", "ostrzeżeń")} do potwierdzenia`
      : "Brak aktywnych alarmów";
  const sub = critical
    ? "Zweryfikuj zdarzenie i potwierdź alarm."
    : live
      ? "Podgląd na żywo aktywny."
      : "Brak połączenia na żywo, dane odświeżane co 30 s.";

  const linked = nodes.filter((n) => n.link === "ok").length;
  const armed = nodes.filter((n) => n.flags.armed).length;
  const online = gateways.filter((g) => g.state === "online").length;
  const dark = state === "alarm";

  return (
    <section
      className={cx(
        "rounded-3xl p-5 ring-1 sm:p-6",
        state === "alarm" && "animate-glow bg-danger-600 text-white ring-danger-700",
        state === "warn" && "bg-warn-50 ring-warn-100",
        state === "calm" && "bg-white shadow-xs ring-brand-200/70 shadow-brand-900/5",
      )}
    >
      <div className="flex flex-col gap-5 lg:flex-row lg:items-center">
        <div className="flex items-center gap-4 lg:flex-1">
          <IconTile size="lg" tone={dark ? "onDark" : state === "warn" ? "warn" : "solid"}>
            {state === "calm" ? <ShieldCheckIcon /> : <ShieldAlertIcon />}
          </IconTile>
          <div>
            <div
              className={cx(
                "text-[11px] font-bold tracking-[0.14em] uppercase",
                dark ? "text-white/75" : state === "warn" ? "text-warn-700" : "text-brand-600",
              )}
            >
              Stan systemu
            </div>
            <div className="text-xl font-semibold tracking-tight sm:text-2xl">{title}</div>
            <div className={cx("text-sm", dark ? "text-white/80" : "text-muted")}>{sub}</div>
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:w-[620px]">
          <Kpi label="Czujniki połączone" value={`${linked}/${nodes.length}`} dark={dark} />
          <Kpi label="Uzbrojone" value={`${armed}/${nodes.length}`} dark={dark} />
          <Kpi label="Bramki online" value={`${online}/${gateways.length}`} dark={dark} />
          <Kpi label="Aktywne alarmy" value={alarms.length} dark={dark} />
        </dl>
      </div>
    </section>
  );
}

function Kpi({ label, value, dark }: { label: string; value: ReactNode; dark: boolean }) {
  return (
    <div
      className={cx(
        "flex flex-col-reverse rounded-2xl px-4 py-3",
        dark ? "bg-white/12" : "bg-brand-50 ring-1 ring-brand-100 ring-inset",
      )}
    >
      <dt className={cx("truncate text-xs", dark ? "text-white/75" : "text-muted")}>{label}</dt>
      <dd className="text-2xl font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ alarmy

function AlarmRow({ a, onAck }: { a: Alarm; onAck: () => void }) {
  const critical = a.severity === "critical";
  const where = `${dateTime(a.ts)} · ${a.gw ?? "-"}${a.node ? `/${a.node}` : ""} · ${a.detail}`;
  return (
    <div
      className={cx(
        "flex items-center gap-3 rounded-2xl p-3 pr-3.5 ring-1",
        critical ? "bg-danger-50 ring-danger-200" : "bg-white ring-brand-200/70",
      )}
    >
      <IconTile tone={critical ? "danger" : a.severity === "warning" ? "warn" : "brand"}>
        {a.severity === "info" ? <BellIcon /> : <ShieldAlertIcon />}
      </IconTile>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className={cx("truncate text-sm font-semibold", critical && "text-danger-700")}>
            {ALARM_LABEL[a.kind] ?? a.kind}
          </span>
          {critical && (
            <Pill tone="dangerSolid" className="px-2 py-0.5 text-[10px] tracking-wider uppercase">
              krytyczny
            </Pill>
          )}
        </div>
        <div className="mt-0.5 truncate text-xs text-muted" title={where}>
          {where}
        </div>
      </div>
      <Button size="sm" onClick={onAck} title="Potwierdź alarm">
        <CheckIcon />
        <span className="hidden sm:inline">Potwierdź</span>
      </Button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ czujnik

const LINK_TONE: Record<string, PillTone> = { ok: "brand", lost: "dangerSolid", joining: "warn", unknown: "neutral" };

function SignalBars({ dbm }: { dbm: number | null | undefined }) {
  const level =
    dbm === null || dbm === undefined ? 0 : dbm >= -70 ? 4 : dbm >= -85 ? 3 : dbm >= -100 ? 2 : dbm >= -110 ? 1 : 0;
  const heights = ["h-1.5", "h-2.5", "h-3", "h-4"];
  return (
    <span className="inline-flex h-4 items-end gap-0.5" aria-hidden="true">
      {heights.map((h, i) => (
        <span key={h} className={cx("w-1 rounded-sm", h, i < level ? "bg-brand-600" : "bg-brand-200")} />
      ))}
    </span>
  );
}

function Metric({ label, value, rssi }: { label: string; value: ReactNode; rssi?: number | null }) {
  return (
    <div className="rounded-xl bg-brand-50 px-3 py-2.5 ring-1 ring-brand-100 ring-inset">
      <dt className="text-[10px] font-semibold tracking-wider text-muted uppercase">{label}</dt>
      <dd className="mt-1 flex items-center justify-between gap-2 text-sm font-semibold tabular-nums">
        {value}
        {rssi !== undefined && <SignalBars dbm={rssi} />}
      </dd>
    </div>
  );
}

function NodeCard({ n, onCommand }: { n: SensorNode; onCommand: (action: string) => void }) {
  const f = n.flags;
  const s = n.status;
  const armedMismatch = n.armed_requested !== null && f.armed !== undefined && n.armed_requested !== f.armed;
  const lost = n.link === "lost";
  return (
    <article className={cx(card, "p-4 sm:p-5", lost && "ring-2 ring-danger-600/50")}>
      <div className="flex items-start gap-3">
        <IconTile tone={lost ? "danger" : "brand"}>
          <BlindIcon />
        </IconTile>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate font-semibold">{n.name || "czujnik"}</h3>
            <Pill tone={LINK_TONE[n.link] ?? "neutral"} dot>
              {LINK_LABEL[n.link] ?? n.link}
            </Pill>
          </div>
          <div className="mt-0.5 font-mono text-xs text-muted">
            0x{n.node} · {n.gw}
          </div>
        </div>
        <div className="text-right text-xs leading-tight text-muted">
          ostatnio
          <div className="font-semibold text-ink tabular-nums">{time(n.last_seen)}</div>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-1.5">
        {f.armed ? (
          <Pill tone="solid">
            <LockIcon />
            uzbrojony
          </Pill>
        ) : (
          <Pill>
            <UnlockIcon />
            rozbrojony
          </Pill>
        )}
        {armedMismatch && <Pill tone="warn">synchronizacja stanu…</Pill>}
        {f.local_alarm && <Pill tone="danger">alarm lokalny</Pill>}
        {f.tamper && <Pill tone="danger">obudowa otwarta</Pill>}
        {f.jammed && <Pill tone="danger">zagłuszanie</Pill>}
        {f.pending && <Pill tone="warn">zaległe zdarzenia</Pill>}
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Metric label="RSSI do bramki" value={dbm(s.rssi_up_dbm)} rssi={s.rssi_up_dbm} />
        <Metric label="RSSI do czujnika" value={dbm(s.rssi_down_dbm)} rssi={s.rssi_down_dbm} />
        <Metric label="Tło przy czujniku" value={dbm(s.noise_floor_dbm)} />
        <Metric label="Impulsy od startu" value={s.pulse_total ?? "-"} />
        <Metric label="Czas pracy" value={duration(s.uptime_s)} />
        <Metric label="Wiek sesji" value={duration(s.session_age_s)} />
      </dl>

      <div className="mt-4 flex flex-wrap gap-2 border-t border-brand-100 pt-4">
        <Button variant="primary" size="sm" onClick={() => onCommand("arm")} disabled={f.armed === true}>
          <LockIcon />
          Uzbrój
        </Button>
        <Button size="sm" onClick={() => onCommand("disarm")} disabled={f.armed === false}>
          <UnlockIcon />
          Rozbrój
        </Button>
        <Button variant="ghost" size="sm" onClick={() => onCommand("identify")}>
          <LocateIcon />
          Identyfikuj
        </Button>
        <Button variant="ghost" size="sm" onClick={() => onCommand("rekey")}>
          <KeyIcon />
          Nowy klucz
        </Button>
      </div>
    </article>
  );
}
