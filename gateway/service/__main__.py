"""Uruchomienie bramki.

    uv run python -m service                          # RPi: RFM95, ustawienia z RG_* (service/config.py)
    uv run python -m service --sim                    # bez sprzętu: wirtualny czujnik w symulowanym eterze
    uv run python -m service --sim --mqtt-host localhost   # demo z centralą na laptopie
"""
import argparse
import logging
import signal
import sys
import time

from radio.sx1276 import load_params

from . import registry
from .config import Config
from .gateway import Gateway
from .uplink import MemoryUplink, MqttUplink

log = logging.getLogger("rg")


def demo_script(nodes, period):
    state = {"next": time.monotonic() + period, "n": 0}

    def run(now):
        if now >= state["next"] and nodes[0].session is not None:
            state["next"] = now + period
            state["n"] += 1
            pulses = 3 if state["n"] % 2 == 0 else 1
            log.info("SYMULACJA: %d impuls(y) na czujniku %s", pulses, nodes[0].entry.label)
            nodes[0].press(pulses)
    return run


def main(argv=None):
    cfg = Config.from_env()
    ap = argparse.ArgumentParser(prog="python -m service", description="Bramka Roller Guard")
    ap.add_argument("--sim", action="store_true", help="symulowany eter z wirtualnymi czujnikami zamiast RFM95")
    ap.add_argument("--gw-id", default=cfg.gw_id)
    ap.add_argument("--nodes", default=cfg.nodes, help="rejestr czujników (secrets/nodes.json)")
    ap.add_argument("--mqtt-host", default=cfg.mqtt_host, help="broker centrali; brak = tylko log")
    ap.add_argument("--mqtt-port", type=int, default=cfg.mqtt_port)
    ap.add_argument("--pki-dir", default=cfg.pki_dir)
    ap.add_argument("--poll", type=int, default=cfg.poll_interval_s, help="T_poll [s]")
    ap.add_argument("--sim-events", type=float, default=0, metavar="S",
                    help="w symulacji: impulsy co S sekund (na przemian 1 impuls i seria 3 = alarm)")
    ap.add_argument("--no-hop", action="store_true", help="bez skakania po kanałach (tylko 868,3 MHz)")
    ap.add_argument("--log-level", default=cfg.log_level)
    a = ap.parse_args(argv)
    cfg.hopping = cfg.hopping and not a.no_hop
    cfg.gw_id, cfg.nodes, cfg.mqtt_host, cfg.mqtt_port = a.gw_id, a.nodes, a.mqtt_host, a.mqtt_port
    cfg.pki_dir, cfg.poll_interval_s, cfg.radio = a.pki_dir, a.poll, "sim" if a.sim else cfg.radio

    logging.basicConfig(level=a.log_level.upper(), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                        stream=sys.stdout)
    nodes = registry.load(cfg.nodes)
    log.info("rejestr: %s", ", ".join(map(repr, nodes.values())))
    hop_key = registry.load_hop_key(cfg.nodes)
    if cfg.hopping and hop_key is None:
        sys.exit(f"{cfg.nodes}: brak hop_key (klucz sieci do skakania po kanałach). Uruchom "
                 "tools/provision_node.py --addr <adres>, który go dopisze, albo wyłącz skakanie: --no-hop / RG_HOPPING=0")

    if cfg.mqtt_host:
        uplink = MqttUplink(cfg.gw_id, cfg.mqtt_host, cfg.mqtt_port, cfg.pki("ca.crt"),
                            cfg.pki(f"{cfg.gw_id}.crt"), cfg.pki(f"{cfg.gw_id}.key"))
    else:
        uplink = MemoryUplink(echo=True)

    if cfg.radio == "sim":
        from .sim import SimAir, SimNode
        sim_nodes = [SimNode(e, time.monotonic, hop_key=hop_key) for e in nodes.values()]
        radio = SimAir(time.monotonic, sim_nodes, realtime=True)
        if a.sim_events > 0:
            radio.script = demo_script(sim_nodes, a.sim_events)
        log.warning("TRYB SYMULACJI: wirtualne czujniki %s", ", ".join(e.label for e in nodes.values()))
    else:
        from .radio import Sx1276Radio
        radio = Sx1276Radio(load_params())

    gw = Gateway(cfg, nodes, radio, uplink, hop_key=hop_key)

    def stop(*_):
        log.info("zatrzymanie")
        if hasattr(uplink, "close"):
            uplink.close()
        if hasattr(radio, "close"):
            radio.close()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    gw.run_forever()


if __name__ == "__main__":
    main()
