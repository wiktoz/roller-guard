"""Usługa bramki Roller Guard: radio <-> sesje czujników <-> MQTT.

Rdzeń (gateway.Gateway) nie zależy od sprzętu ani sieci: radio, uplink MQTT i zegar są
wstrzykiwane. Dzięki temu ta sama logika działa na RPi z modułem RFM95, w testach
z symulowanym eterem (service.sim) i w trybie demonstracyjnym bez sprzętu.
"""
