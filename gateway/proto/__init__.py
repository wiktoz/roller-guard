"""Protokół radiowy Roller Guard, wersja 1. Specyfikacja: docs/02-protokol.md.

Moduły:
    constants  stałe (lustro common/rg_protocol.h)
    frame      nagłówek, walidacja ramki, nonce CCM
    crypto     AES-128-CCM, KDF klucza sesyjnego
    messages   wiadomości w ładunku DATA
    join       ustanowienie sesji (JOIN_REQ / JOIN_ACK)
    session    szyfrowanie ramek DATA, ochrona przed powtórzeniem i opóźnieniem
    vectors    wektory testowe dla firmware (common/rg_test_vectors.h)
"""
