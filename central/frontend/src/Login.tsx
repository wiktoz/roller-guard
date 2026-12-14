import { FormEvent, useState } from "react";
import { api, ApiError } from "./api";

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
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <h1>Roller Guard</h1>
        <p className="muted">Panel operatora centrali</p>
        <label>
          Użytkownik
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus />
        </label>
        <label>
          Hasło
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
          />
        </label>
        {error && <div className="error">{error}</div>}
        <button className="primary" disabled={busy || !username || !password}>
          Zaloguj
        </button>
      </form>
    </div>
  );
}
