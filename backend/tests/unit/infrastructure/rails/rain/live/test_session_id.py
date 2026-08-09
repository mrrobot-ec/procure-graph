"""The sessionid helper follows Rain's exact RSA-OAEP/SHA-1 recipe."""

import base64

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from procuregraph.infrastructure.rails.rain.live.session_id import RainSessionIdGenerator


def rsa_keypair() -> tuple[rsa.RSAPrivateKey, bytes]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, public_pem


def test_generated_header_decrypts_to_base64_of_the_hex_secret(tmp_path) -> None:
    private_key, public_pem = rsa_keypair()
    public_key_path = tmp_path / "rain-public.pem"
    public_key_path.write_bytes(public_pem)
    secret = "0123456789abcdef0123456789abcdef"  # noqa: S105 - test-only input

    generated = RainSessionIdGenerator.from_path(public_key_path).generate()
    deterministic = RainSessionIdGenerator(public_pem, lambda _size: secret).generate()
    decrypted = private_key.decrypt(
        base64.b64decode(deterministic.header_value),
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA1()),  # noqa: S303 - Rain contract
            algorithm=hashes.SHA1(),  # noqa: S303 - Rain contract
            label=None,
        ),
    )

    assert len(base64.b64decode(generated.header_value)) == 256
    assert deterministic.secret_hex == secret
    assert decrypted == base64.b64encode(bytes.fromhex(secret))


@pytest.mark.parametrize("secret", ["short", "z" * 32])
def test_invalid_secret_factory_output_is_rejected(secret: str) -> None:
    _, public_pem = rsa_keypair()

    with pytest.raises(ValueError, match="32 hexadecimal"):
        RainSessionIdGenerator(public_pem, lambda _size: secret).generate()


def test_non_rsa_public_key_is_rejected() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    with pytest.raises(ValueError, match="RSA"):
        RainSessionIdGenerator(public_pem)
