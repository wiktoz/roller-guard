export const time = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString("pl-PL", { hour12: false }) : "-";

export const dateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("pl-PL", { hour12: false }) : "-";

export function duration(s: number | null | undefined): string {
  if (s === null || s === undefined) return "-";
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
  return `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`;
}

export const dbm = (v: number | null | undefined) => (v === null || v === undefined ? "-" : `${v} dBm`);

export const ALARM_LABEL: Record<string, string> = {
  intrusion_fast: "Włamanie: szybkie podnoszenie rolety",
  intrusion_slow: "Włamanie: powolne podnoszenie rolety",
  tamper: "Otwarcie obudowy czujnika",
  tamper_closed: "Obudowa zamknięta",
  local_alarm: "Alarm lokalny czujnika",
  supervision_lost: "Utrata łączności z czujnikiem",
  supervision_restored: "Łączność z czujnikiem przywrócona",
  jamming: "Zagłuszanie kanału radiowego",
  jamming_cleared: "Koniec zagłuszania",
  node_jammed: "Czujnik zgłasza zagłuszanie",
  auth_failures: "Odrzucone ramki: możliwy atak radiowy",
  uid_mismatch: "Podmieniony czujnik (inny UID)",
  gateway_offline: "Bramka niedostępna",
  gateway_online: "Bramka znów w sieci",
};

export const ACTION_LABEL: Record<string, string> = {
  arm: "Uzbrój",
  disarm: "Rozbrój",
  identify: "Identyfikuj",
  rekey: "Nowy klucz sesji",
};

export const LINK_LABEL: Record<string, string> = {
  ok: "połączony",
  lost: "BRAK ŁĄCZNOŚCI",
  joining: "łączenie",
  unknown: "nieznany",
};

export const COMMAND_STATUS: Record<string, string> = {
  sent: "wysłana",
  done: "wykonana",
  rejected: "odrzucona",
  failed: "nieudana",
};

// Polska odmiana po liczebniku: 1 alarm, 2 alarmy, 5 alarmów
export function plural(n: number, one: string, few: string, many: string): string {
  if (n === 1) return one;
  const d = n % 10;
  const dd = n % 100;
  return d >= 2 && d <= 4 && (dd < 12 || dd > 14) ? few : many;
}
