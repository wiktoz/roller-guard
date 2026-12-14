// Klient API. Sesja w ciasteczku HttpOnly (SameSite=Strict), więc JS nigdy nie widzi tokenu.

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* odpowiedź bez JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T,>(path: string) => call<T>("GET", path),
  post: <T,>(path: string, body: unknown = {}) => call<T>("POST", path, body),
};

export type LiveMessage = { type: string; data: any };

// WebSocket z ponownym łączeniem (1 s, 2 s, 4 s ... 30 s)
export function connectLive(onMessage: (m: LiveMessage) => void, onState: (up: boolean) => void): () => void {
  let ws: WebSocket | null = null;
  let delay = 1000;
  let closed = false;
  let timer: number | undefined;

  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/api/ws`);
    ws.onopen = () => {
      delay = 1000;
      onState(true);
    };
    ws.onmessage = (e) => {
      try {
        onMessage(JSON.parse(e.data));
      } catch {
        /* pomijamy niepoprawną wiadomość */
      }
    };
    ws.onclose = () => {
      onState(false);
      if (!closed) {
        timer = window.setTimeout(open, delay);
        delay = Math.min(delay * 2, 30000);
      }
    };
  };
  open();
  return () => {
    closed = true;
    window.clearTimeout(timer);
    ws?.close();
  };
}
