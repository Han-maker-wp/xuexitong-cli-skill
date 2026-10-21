"""AES helper for Chaoxing's passport2 login.

Reverse-engineered from ``passport2.chaoxing.com``'s ``login.js`` (2026-09):
both the phone number and the password are AES-CBC encrypted with a fixed key that
is also used as the IV, PKCS#7 padded, then Base64 encoded.
"""

from __future__ import annotations

import base64

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

KEY = b"u2oh6Vu^HWe4_AES"
BLOCK = 16


def aes_encrypt(text: str, key: bytes = KEY) -> str:
    """AES-CBC(no salt, key==iv) + PKCS7 + Base64 — the exact wire format."""
    cipher = AES.new(key, AES.MODE_CBC, key)
    return base64.b64encode(cipher.encrypt(pad(text.encode("utf-8"), BLOCK))).decode("ascii")


def aes_decrypt(token: str, key: bytes = KEY) -> str:
    """Inverse of :func:`aes_encrypt` — used by tests and cookie debugging."""
    from Crypto.Util.Padding import unpad

    raw = base64.b64decode(token)
    cipher = AES.new(key, AES.MODE_CBC, key)
    return unpad(cipher.decrypt(raw), BLOCK).decode("utf-8")
