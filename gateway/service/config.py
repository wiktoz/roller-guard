"""Konfiguracja bramki ze zmiennych środowiskowych (RG_*), nadpisywana argumentami wiersza poleceń.

Na RPi zmienne ustawia plik /etc/roller-guard/gateway.env czytany przez jednostkę systemd
(gateway/deploy/). Lokalnie: argumenty, patrz `uv run python -m service --help`.
"""
import os
from dataclasses import dataclass

from proto.constants import POLL_INTERVAL_S

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


@dataclass
class Config:
    gw_id: str = "gw-01"
    nodes: str = os.path.join(REPO, "secrets", "nodes.json")
    radio: str = "sx1276"               # sx1276 | sim
    mqtt_host: str | None = None        # None = bez centrali (wiadomości tylko w logu)
    mqtt_port: int = 8883
    pki_dir: str = os.path.join(REPO, "secrets", "pki")
    poll_interval_s: int = POLL_INTERVAL_S
    armed_default: bool = True          # bezpieczny domyślnie: uzbrojony, dopóki centrala nie rozbroi
    hopping: bool = True                # skakanie po kanałach (wymaga hop_key w rejestrze węzłów)
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env=os.environ):
        c = cls()
        c.gw_id = env.get("RG_GW_ID", c.gw_id)
        c.nodes = env.get("RG_NODES", c.nodes)
        c.radio = env.get("RG_RADIO", c.radio)
        c.mqtt_host = env.get("RG_MQTT_HOST", c.mqtt_host) or None
        c.mqtt_port = int(env.get("RG_MQTT_PORT", c.mqtt_port))
        c.pki_dir = env.get("RG_PKI_DIR", c.pki_dir)
        c.poll_interval_s = int(env.get("RG_POLL_INTERVAL_S", c.poll_interval_s))
        c.armed_default = env.get("RG_ARMED_DEFAULT", "1") not in ("0", "false", "no")
        c.hopping = env.get("RG_HOPPING", "1") not in ("0", "false", "no")
        c.log_level = env.get("RG_LOG_LEVEL", c.log_level)
        return c

    def pki(self, name):
        return os.path.join(self.pki_dir, name)
