"""Klient MQTT backendu: TLS 1.3 + certyfikat 'backend' (ACL: czyta tematy bramek, pisze komendy)."""
import json
import logging
import ssl

import paho.mqtt.client as mqtt

log = logging.getLogger("rg.mqtt")


class BackendMqtt:
    def __init__(self, settings, ingest):
        self.ingest = ingest
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=settings.mqtt_client_id,
                                  protocol=mqtt.MQTTv311, clean_session=False)
        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=settings.pki_ca)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(settings.pki_cert, settings.pki_key)
        self.client.tls_set_context(ctx)
        self.client.on_connect = self._on_connect
        self.client.on_message = lambda c, u, m: self.ingest.handle(m.topic, m.payload)
        self.client.reconnect_delay_set(1, 30)
        self.client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT: odrzucone połączenie: %s", reason_code)
            return
        log.info("MQTT: połączono, subskrybuję rg/v1/gw/#")
        client.subscribe("rg/v1/gw/#", qos=1)

    def send_command(self, gw, payload):
        info = self.client.publish(f"rg/v1/gw/{gw}/cmd", json.dumps(payload), qos=1)
        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def close(self):
        self.client.loop_stop()
        self.client.disconnect()
