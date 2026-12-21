import { FormEvent, useState } from "react";
import { api, ApiError } from "./api";
import { LockIcon, ShieldAlertIcon } from "./icons";
import { Brand, Button } from "./ui";

const input =
  "mt-1.5 block w-full rounded-xl border-0 bg-brand-50/60 px-3.5 py-2.5 text-sm text-ink ring-1 ring-brand-200 " +
  "transition outline-none placeholder:text-muted/60 focus:bg-white focus:ring-2 focus:ring-brand-600";

const label = "block text-[11px] font-semibold tracking-wider text-muted uppercase";

export default function Login({ onLogin }: { onLogin: (user: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api.post<{ user: string }>("/api/login", { username, password });
      onLogin(r.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Brak połączenia z centralą");
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-grid p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex justify-center">
          <Brand sub="Panel operatora centrali" />
        </div>

        <form onSubmit={submit} className="rounded-3xl bg-white p-7 shadow-xl ring-1 shadow-brand-900/5 ring-brand-200/80">
          <h1 className="text-xl font-semibold tracking-tight">Zaloguj się</h1>
          <p className="mt-1 text-sm text-muted">Dostęp tylko dla operatorów centrali.</p>

          <div className="mt-6 space-y-4">
            <label className={label}>
              Użytkownik
              <input
                className={input}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                autoFocus
              />
            </label>
            <label className={label}>
              Hasło
              <input
                className={input}
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
            </label>
          </div>

          {error && (
            <div className="mt-4 flex items-center gap-2 rounded-xl bg-danger-50 px-3 py-2.5 text-sm font-medium text-danger-700 ring-1 ring-danger-100">
              <ShieldAlertIcon className="size-4 shrink-0" />
              {error}
            </div>
          )}

          <Button variant="primary" size="lg" className="mt-6 w-full" disabled={busy || !username || !password}>
            {busy ? "Logowanie…" : "Zaloguj"}
          </Button>
        </form>

        <p className="mt-6 flex items-center justify-center gap-1.5 text-xs text-muted">
          <LockIcon className="size-3.5" />
          Połączenie z centralą szyfrowane (HTTPS)
        </p>
      </div>
    </div>
  );
}
