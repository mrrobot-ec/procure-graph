"""At-rest sealing for prepared payloads: round-trip, tamper-evidence, config."""

import pytest

from procuregraph.infrastructure.rails.x402.crypto import (
    ENCRYPTION_KEY_ENV,
    SealError,
    seal,
    secret_from_env,
    unseal,
)

SECRET = b"unit-test-encryption-key"


def test_round_trip_recovers_the_exact_bytes():
    plaintext = b"PAYMENT-SIGNATURE header bytes"

    assert unseal(SECRET, seal(SECRET, plaintext)) == plaintext


def test_sealing_is_randomized_but_both_decrypt():
    first = seal(SECRET, b"same")
    second = seal(SECRET, b"same")

    assert first != second, "a fresh nonce must be used per seal"
    assert unseal(SECRET, first) == unseal(SECRET, second) == b"same"


def test_empty_payloads_round_trip():
    assert unseal(SECRET, seal(SECRET, b"")) == b""


def test_a_payload_longer_than_one_block_round_trips():
    plaintext = bytes(range(256)) * 3

    assert unseal(SECRET, seal(SECRET, plaintext)) == plaintext


def test_a_tampered_ciphertext_fails_authentication():
    sealed = bytearray(seal(SECRET, b"do not tamper"))
    sealed[20] ^= 0x01

    with pytest.raises(SealError, match="failed authentication"):
        unseal(SECRET, bytes(sealed))


def test_a_wrong_key_fails_authentication():
    with pytest.raises(SealError, match="failed authentication"):
        unseal(b"a-different-key", seal(SECRET, b"secret"))


def test_a_truncated_payload_is_rejected():
    with pytest.raises(SealError, match="too short"):
        unseal(SECRET, b"short")


def test_secret_from_env_reads_the_configured_key():
    assert secret_from_env({ENCRYPTION_KEY_ENV: "configured"}) == b"configured"


@pytest.mark.parametrize("environ", [{}, {ENCRYPTION_KEY_ENV: ""}])
def test_an_absent_or_empty_key_is_a_configuration_error(environ: dict[str, str]):
    with pytest.raises(SealError, match=ENCRYPTION_KEY_ENV):
        secret_from_env(environ)


def test_secret_from_env_defaults_to_the_process_environment(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv(ENCRYPTION_KEY_ENV, "from-process")

    assert secret_from_env() == b"from-process"
