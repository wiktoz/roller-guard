"""Prymitywy kryptograficzne: AES-128-CCM (znacznik 8 B) i KDF klucza sesyjnego (HMAC-SHA256)."""
import hashlib
import hmac

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM

from .constants import KDF_LABEL, KEY_LEN, MIC_LEN, NONCE_LEN


class AuthError(Exception):
    """Znacznik MIC się nie zgadza: zły klucz, zmieniona ramka albo podróbka."""


def seal(key, nonce, aad, plaintext):
    """Szyfruje i uwierzytelnia. Zwraca szyfrogram || MIC (8 B)."""
    _check(key, nonce)
    return AESCCM(key, tag_length=MIC_LEN).encrypt(nonce, plaintext, aad)


def unseal(key, nonce, aad, ciphertext_and_mic):
    """Sprawdza MIC i odszyfrowuje. Przy niezgodności rzuca AuthError."""
    _check(key, nonce)
    try:
        return AESCCM(key, tag_length=MIC_LEN).decrypt(nonce, ciphertext_and_mic, aad)
    except InvalidTag:
        raise AuthError("niepoprawny MIC") from None


def derive_session(k_node, node_addr, nonce_n, nonce_g):
    """Klucz sesyjny i identyfikator sesji.

    HMAC-SHA256(K_node, "RG1" | adres węzła (2 B) | nonce_n (8 B) | nonce_g (8 B))
    -> bajty 0..15 to K_s, bajt 16 to sid.
    """
    msg = KDF_LABEL + node_addr.to_bytes(2, "big") + bytes(nonce_n) + bytes(nonce_g)
    out = hmac.new(k_node, msg, hashlib.sha256).digest()
    return out[:KEY_LEN], out[KEY_LEN]


def aes_block(key, block):
    """Jeden blok AES-128 (ECB). Używane tylko do wyznaczania kanału (proto/hop.py)."""
    if len(key) != KEY_LEN or len(block) != 16:
        raise ValueError("AES: klucz i blok muszą mieć po 16 B")
    enc = Cipher(algorithms.AES(bytes(key)), modes.ECB()).encryptor()
    return enc.update(bytes(block)) + enc.finalize()


def _check(key, nonce):
    if len(key) != KEY_LEN:
        raise ValueError(f"klucz musi mieć {KEY_LEN} B")
    if len(nonce) != NONCE_LEN:
        raise ValueError(f"nonce musi mieć {NONCE_LEN} B")
