"""Uplink bramka -> centrala: MQTT po TLS 1.3 z wzajemnym uwierzytelnieniem (docs/02-protokol.md, rozdz. 10).

Tematy: rg/v1/gw/{gw}/<podtemat>. Bramka publikuje status (retained, z Last Will "offline"),
zdarzenia, statusy czujników, alarmy i wyniki komend; subskrybuje rg/v1/gw/{gw}/cmd.
Komendy trafiają do kolejki odczytywanej przez pętlę główną (paho działa we własnym wątku).
"""
import json
import logging
import queue
import ssl

log = logging.getLogger("rg.uplink")

MAX_CMD_BYTES = 1024


def topic_prefix(gw_id):
    return f"rg/v1/gw/{gw_id}"


class MemoryUplink:
    """Uplink w pamięci: testy i praca bez centrali (wiadomości idą tylko do logu)."""

    def __init__(self, echo=False):
        self.sent = []
        self.inbox = []
        self.echo = echo

    def publish(self, subtopic, payload, retain=False):
        self.sent.append((subtopic, payload, retain))
        if self.echo:
            log.info("MQTT %s %s", subtopic, json.dumps(payload, ensure_ascii=False))

    def commands(self):
        out, self.inbox = self.inbox, []
        return out

    def of(self, subtopic):
        return [p for t, p, _ in self.sent if t == subtopic]


class MqttUplink:
    def __init__(self, gw_id, host, port, ca, cert, key):
        import paho.mqtt.client as mqtt

        self.prefix = topic_prefix(gw_id)
        self.cmds = queue.Queue(maxsize=64)
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=gw_id, protocol=mqtt.MQTTv311)

        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(cert, key)
        self.client.tls_set_context(ctx)

        self.client.will_set(f"{self.prefix}/status", json.dumps({"v": 1, "state": "offline"}), qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(1, 30)
        self.client.connect_async(host, port, keepalive=30)
        self.client.loop_start()
        log.info("MQTT: łączę z %s:%d jako %s", host, port, gw_id)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT: połączenie odrzucone: %s", reason_code)
            return
        log.info("MQTT: połączono")
        client.subscribe(f"{self.prefix}/cmd", qos=1)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning("MQTT: rozłączono (%s), ponawiam", reason_code)

    def _on_message(self, client, userdata, msg):
        if len(msg.payload) > MAX_CMD_BYTES:
            log.warning("MQTT: za długa komenda (%d B): pominięta", len(msg.payload))
            return
        try:
            cmd = json.loads(msg.payload)
        except ValueError:
            log.warning("MQTT: komenda nie jest JSON-em: pominięta")
            return
        try:
            self.cmds.put_nowait(cmd)
        except queue.Full:
            log.warning("MQTT: kolejka komend pełna: pominięta")

    def publish(self, subtopic, payload, retain=False):
        self.client.publish(f"{self.prefix}/{subtopic}", json.dumps(payload, ensure_ascii=False), qos=1, retain=retain)

    def commands(self):
        out = []
        while True:
            try:
                out.append(self.cmds.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        self.client.publish(f"{self.prefix}/status", json.dumps({"v": 1, "state": "offline"}), qos=1, retain=True)
        self.client.loop_stop()
        self.client.disconnect()
