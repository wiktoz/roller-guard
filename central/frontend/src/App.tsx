import { useEffect, useState } from "react";
import { api } from "./api";
import Dashboard from "./Dashboard";
import Login from "./Login";

export default function App() {
  const [user, setUser] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    api
      .get<{ user: string }>("/api/me")
      .then((r) => setUser(r.user))
      .catch(() => setUser(null));
  }, []);

  if (user === undefined)
    return (
      <div className="grid min-h-screen place-items-center bg-grid">
        <div className="flex items-center gap-3 text-sm text-muted">
          <span className="size-4 animate-spin rounded-full border-2 border-brand-200 border-t-brand-600" />
          Ładowanie…
        </div>
      </div>
    );
  if (user === null) return <Login onLogin={setUser} />;
  return (
    <Dashboard
      user={user}
      onLogout={async () => {
        await api.post("/api/logout").catch(() => undefined);
        setUser(null);
      }}
      onSessionExpired={() => setUser(null)}
    />
  );
}
