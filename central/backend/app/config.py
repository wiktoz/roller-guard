"""Konfiguracja backendu ze zmiennych środowiskowych (w kontenerze ustawia je central/compose.yaml)."""
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./rollerguard.db"
    mqtt_host: str | None = None                    # None = bez MQTT (testy)
    mqtt_port: int = 8883
    mqtt_client_id: str = "backend"
    pki_ca: str = "../../secrets/pki/ca.crt"
    pki_cert: str = "../../secrets/pki/backend.crt"
    pki_key: str = "../../secrets/pki/backend.key"
    users_file: str = "../../secrets/central/users.json"
    cookie_secure: bool = True
    session_hours: int = 12
    trusted_proxy_header: str = "x-forwarded-for"   # Caddy przed backendem

    @classmethod
    def from_env(cls):
        e = os.environ
        d = cls()
        return cls(
            database_url=e.get("DATABASE_URL", d.database_url),
            mqtt_host=e.get("RG_MQTT_HOST") or None,
            mqtt_port=int(e.get("RG_MQTT_PORT", d.mqtt_port)),
            mqtt_client_id=e.get("RG_MQTT_CLIENT_ID", d.mqtt_client_id),
            pki_ca=e.get("RG_PKI_CA", d.pki_ca),
            pki_cert=e.get("RG_PKI_CERT", d.pki_cert),
            pki_key=e.get("RG_PKI_KEY", d.pki_key),
            users_file=e.get("RG_USERS_FILE", d.users_file),
            cookie_secure=e.get("RG_COOKIE_SECURE", "1") not in ("0", "false"),
            session_hours=int(e.get("RG_SESSION_HOURS", d.session_hours)),
        )
