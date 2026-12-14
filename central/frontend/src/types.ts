// Kształty danych z backendu (central/backend/app/schemas.py)

export type Severity = "critical" | "warning" | "info";

export interface Gateway {
  gw: string;
  state: "online" | "offline" | "unknown";
  noise_floor_dbm: number | null;
  jamming: boolean;
  uptime_s: number | null;
  last_seen: string | null;
}

export interface NodeFlags {
  armed?: boolean;
  local_alarm?: boolean;
  tamper?: boolean;
  jammed?: boolean;
  pending?: boolean;
}

export interface NodeStatus {
  rssi_up_dbm?: number | null;
  rssi_down_dbm?: number | null;
  noise_floor_dbm?: number | null;
  pulse_total?: number | null;
  pending?: number | null;
  uptime_s?: number | null;
  session_age_s?: number | null;
}

export interface SensorNode {
  gw: string;
  node: string;
  name: string;
  link: "ok" | "lost" | "joining" | "unknown";
  armed_requested: boolean | null;
  flags: NodeFlags;
  status: NodeStatus;
  last_seen: string | null;
}

export interface RgEvent {
  id: number;
  gw: string;
  node: string;
  event_id: number;
  kind: "pulses" | "tamper";
  ts: string;
  pulses: string[];
  opened: boolean | null;
  via_poll: boolean;
  rssi_dbm: number | null;
  flags: NodeFlags;
  verdict: string;
}

export interface Alarm {
  id: number;
  ts: string;
  kind: string;
  severity: Severity;
  source: string;
  gw: string | null;
  node: string | null;
  detail: string;
  acked_at: string | null;
  acked_by: string | null;
}

export interface Command {
  cmd_id: string;
  gw: string;
  node: string;
  action: string;
  arg: number;
  issued_at: string;
  issued_by: string;
  status: "sent" | "done" | "rejected" | "failed";
  detail: string;
}

export interface Overview {
  gateways: Gateway[];
  nodes: SensorNode[];
  alarms: Alarm[];
  server_time: string;
}
