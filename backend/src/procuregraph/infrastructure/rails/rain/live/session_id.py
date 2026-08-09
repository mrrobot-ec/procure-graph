"""Rain scoped-card ``sessionid`` generation at the HTTP boundary."""

from __future__ import annotations

import base64
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_SECRET_PATTERN = re.compile(r"^[0-9a-fA-F]{32}$")


@dataclass(frozen=True, slots=True)
class RainSessionId:
    """Ephemeral secret plus the encrypted header value Rain expects."""

    secret_hex: str
    header_value: str


class RainSessionIdGenerator:
    """Encrypt a fresh 128-bit secret with Rain's RSA-OAEP/SHA-1 recipe."""

    def __init__(
        self,
        public_key_pem: bytes,
        secret_factory: Callable[[int], str] = secrets.token_hex,
    ) -> None:
        public_key = serialization.load_pem_public_key(public_key_pem)
        if not isinstance(public_key, rsa.RSAPublicKey):
            raise ValueError("Rain sessionid public key must be an RSA public key")
        self._public_key = public_key
        self._secret_factory = secret_factory

    @classmethod
    def from_path(cls, path: Path) -> RainSessionIdGenerator:
        """Load the environment-selected public key without embedding it in code."""
        return cls(path.read_bytes())

    def generate(self) -> RainSessionId:
        """Return one secret/header pair; callers discard the secret after issuance."""
        secret_hex = self._secret_factory(16)
        if _SECRET_PATTERN.fullmatch(secret_hex) is None:
            raise ValueError("Rain sessionid secret must be exactly 32 hexadecimal characters")
        secret_base64 = base64.b64encode(bytes.fromhex(secret_hex))
        ciphertext = self._public_key.encrypt(
            secret_base64,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA1()),  # noqa: S303 - Rain contract
                algorithm=hashes.SHA1(),  # noqa: S303 - Rain contract
                label=None,
            ),
        )
        return RainSessionId(secret_hex, base64.b64encode(ciphertext).decode("ascii"))


__all__ = ["RainSessionId", "RainSessionIdGenerator"]
