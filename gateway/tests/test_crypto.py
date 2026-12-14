"""Prymitywy kryptograficzne na wektorach z RFC: te same wektory sprawdza firmware."""
import hashlib
import hmac

import pytest

from proto import crypto, vectors as tv


def test_ccm_rfc3610_packet_vector_1():
    assert crypto.seal(tv.RFC3610_KEY, tv.RFC3610_NONCE, tv.RFC3610_AAD, tv.RFC3610_PT) == tv.RFC3610_CT
    assert crypto.unseal(tv.RFC3610_KEY, tv.RFC3610_NONCE, tv.RFC3610_AAD, tv.RFC3610_CT) == tv.RFC3610_PT


def test_hmac_sha256_rfc4231_case_2():
    assert hmac.new(tv.RFC4231_KEY, tv.RFC4231_DATA, hashlib.sha256).digest() == tv.RFC4231_MAC


@pytest.mark.parametrize("pos", range(31))
def test_ccm_rejects_any_bit_flip(pos):
    ct = bytearray(tv.RFC3610_CT)
    ct[pos] ^= 0x01
    with pytest.raises(crypto.AuthError):
        crypto.unseal(tv.RFC3610_KEY, tv.RFC3610_NONCE, tv.RFC3610_AAD, bytes(ct))


def test_ccm_rejects_changed_aad():
    with pytest.raises(crypto.AuthError):
        crypto.unseal(tv.RFC3610_KEY, tv.RFC3610_NONCE, b"\x01" + tv.RFC3610_AAD[1:], tv.RFC3610_CT)


def test_session_key_depends_on_every_input():
    base = crypto.derive_session(tv.K_NODE, 1, tv.NONCE_N, tv.NONCE_G)
    assert len(base[0]) == 16 and 0 <= base[1] <= 255
    assert crypto.derive_session(bytes(16), 1, tv.NONCE_N, tv.NONCE_G) != base
    assert crypto.derive_session(tv.K_NODE, 2, tv.NONCE_N, tv.NONCE_G) != base
    assert crypto.derive_session(tv.K_NODE, 1, bytes(8), tv.NONCE_G) != base
    assert crypto.derive_session(tv.K_NODE, 1, tv.NONCE_N, bytes(8)) != base
