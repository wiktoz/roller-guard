"""Rozgłaszanie zmian do paneli przez WebSocket. Wątek MQTT woła publish(), pętla asyncio wysyła."""
import asyncio
import json
import logging

log = logging.getLogger("rg.hub")


class Hub:
    def __init__(self):
        self.clients = set()
        self.loop = None

    async def attach(self, ws):
        self.clients.add(ws)

    def detach(self, ws):
        self.clients.discard(ws)

    def publish(self, kind, data):
        if self.loop is None or not self.clients:
            return
        text = json.dumps({"type": kind, "data": data}, default=str, ensure_ascii=False)
        asyncio.run_coroutine_threadsafe(self._send(text), self.loop)

    async def _send(self, text):
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:                   # rozłączony klient
                self.clients.discard(ws)
