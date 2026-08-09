"""At-rest sealing for prepared x402 payloads (design/02 §7 prepared_payload).

Encrypt-then-MAC using only stdlib primitives: an HMAC-SHA256 counter-mode
keystream for confidentiality and a separate HMAC-SHA256 tag over
`nonce || ciphertext` for integrity, with independent sub-keys derived from the
configured secret. Decryption is constant-time-verified and fails closed.

NOTE (handoff): AES-GCM would be preferable, but `cryptography` is not a
declared backend dependency and `pyproject.toml` is a shared file. Swapping the
two functions below for AESGCM is a drop-in change once that dependency lands.
"""

from __future__ import annotations

import hashlib
import hmac
import os

_NONCE_BYTES = 16
_TAG_BYTES = 32
_BLOCK = hashlib.sha256().digest_size
ENCRYPTION_KEY_ENV = "APP_ENCRYPTION_KEY"


class SealError(ValueError):
    """The sealed payload failed authentication or is malformed."""


def _subkeys(secret: bytes) -> tuple[bytes, bytes]:
    encrypt_key = hmac.new(secret, b"procuregraph/x402/enc", hashlib.sha256).digest()
    mac_key = hmac.new(secret, b"procuregraph/x402/mac", hashlib.sha256).digest()
    return encrypt_key, mac_key


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        blocks += hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        counter += 1
    return bytes(blocks[:length])


def seal(secret: bytes, plaintext: bytes) -> bytes:
    """Return `nonce || ciphertext || tag` for storage in a BYTEA column."""
    encrypt_key, mac_key = _subkeys(secret)
    nonce = os.urandom(_NONCE_BYTES)
    stream = _keystream(encrypt_key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream, strict=True))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    return nonce + ciphertext + tag


def unseal(secret: bytes, sealed: bytes) -> bytes:
    """Authenticate then decrypt; any tampering raises SealError."""
    if len(sealed) < _NONCE_BYTES + _TAG_BYTES:
        raise SealError("sealed payload is too short to contain a nonce and tag")
    nonce = sealed[:_NONCE_BYTES]
    ciphertext = sealed[_NONCE_BYTES : len(sealed) - _TAG_BYTES]
    tag = sealed[len(sealed) - _TAG_BYTES :]
    encrypt_key, mac_key = _subkeys(secret)
    if not hmac.compare_digest(tag, hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()):
        raise SealError("sealed payload failed authentication")
    return bytes(
        a ^ b
        for a, b in zip(ciphertext, _keystream(encrypt_key, nonce, len(ciphertext)), strict=True)
    )


def secret_from_env(environ: dict[str, str] | None = None) -> bytes:
    """Read APP_ENCRYPTION_KEY; absent or empty is a configuration error."""
    source = environ if environ is not None else dict(os.environ)
    value = source.get(ENCRYPTION_KEY_ENV, "")
    if not value:
        raise SealError(f"{ENCRYPTION_KEY_ENV} must be set to seal prepared payloads")
    return value.encode("utf-8")


__all__ = ["ENCRYPTION_KEY_ENV", "SealError", "seal", "secret_from_env", "unseal"]
