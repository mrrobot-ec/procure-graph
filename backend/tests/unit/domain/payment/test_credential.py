"""Credential lifecycle: beat-5 proof order and terminal retirement."""

from uuid import UUID

import pytest

from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import (
    CREDENTIAL_TRANSITIONS,
    Credential,
    CredentialState,
)
from procuregraph.domain.payment.errors import InvalidTransitionError
from procuregraph.domain.shared.ids import CredentialId
from procuregraph.domain.shared.money import Money
from tests.unit.domain.payment.conftest import PROPOSAL_ID

LEGAL = [
    (CredentialState.ACTIVE, CredentialState.LOCKED),
    (CredentialState.ACTIVE, CredentialState.USED),
    (CredentialState.ACTIVE, CredentialState.RETIRED),
    (CredentialState.ACTIVE, CredentialState.EXPIRED),
    (CredentialState.LOCKED, CredentialState.ACTIVE),
    (CredentialState.LOCKED, CredentialState.USED),
    (CredentialState.LOCKED, CredentialState.RETIRED),
    (CredentialState.USED, CredentialState.RETIRED),
]


def make_credential() -> Credential:
    return Credential(
        id=CredentialId(UUID(int=0x40)),
        proposal_id=PROPOSAL_ID,
        scope=CardScope("legacybatch", Money(1200, "USD"), 20),
    )


def test_states_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [s.value for s in CredentialState] == [
        "active",
        "locked",
        "used",
        "retired",
        "expired",
    ]


def test_the_table_is_exactly_the_legal_set() -> None:
    table = {
        (current, target)
        for current, targets in CREDENTIAL_TRANSITIONS.items()
        for target in targets
    }
    assert table == set(LEGAL)


def test_the_beat_five_lifecycle_settle_then_retire() -> None:
    credential = make_credential()
    credential.mark_used()
    credential.retire()
    assert credential.state is CredentialState.RETIRED
    with pytest.raises(InvalidTransitionError):
        credential.mark_used()


def test_freeze_then_resolve_unlock_or_settle() -> None:
    credential = make_credential()
    credential.lock()
    credential.unlock()
    assert credential.state is CredentialState.ACTIVE
    credential.lock()
    credential.mark_used()
    assert credential.state is CredentialState.USED


def test_expiry_is_terminal() -> None:
    credential = make_credential()
    credential.expire()
    for move in (credential.lock, credential.unlock, credential.mark_used, credential.retire):
        with pytest.raises(InvalidTransitionError):
            move()
    assert credential.state is CredentialState.EXPIRED


def test_retired_credentials_never_authorize_again() -> None:
    credential = make_credential()
    credential.retire()
    with pytest.raises(InvalidTransitionError) as exc:
        credential.unlock()
    assert exc.value.entity == "credential"


def test_credentials_compare_by_id() -> None:
    assert make_credential() == make_credential()
    assert make_credential() != "not-a-credential"
    assert hash(make_credential()) == hash(make_credential())
