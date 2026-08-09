"""Shared Rain issuer contract; the future sandbox adapter subclasses this unchanged."""

from dataclasses import replace

import pytest

from procuregraph.domain.payment.credential import CredentialState
from procuregraph.infrastructure.rails.rain.errors import (
    IdempotencyConflictError,
    MissingIdempotencyKeyError,
)
from procuregraph.infrastructure.rails.rain.mock_issuer import IssueCardCommand


class RainIssuerContract:
    async def test_issue_is_replayed_by_idempotency_key(self, issuer, issue_command) -> None:
        first = await issuer.issue_card(issue_command)
        replay = await issuer.issue_card(issue_command)

        assert replay == first

    async def test_issue_key_cannot_change_meaning(self, issuer, issue_command) -> None:
        await issuer.issue_card(issue_command)
        changed = replace(issue_command, display_name="different operation")

        with pytest.raises(IdempotencyConflictError):
            await issuer.issue_card(changed)

    async def test_issue_requires_an_idempotency_key(self, issuer, issue_command) -> None:
        keyless: IssueCardCommand = replace(issue_command, idempotency_key=None)

        with pytest.raises(MissingIdempotencyKeyError):
            await issuer.issue_card(keyless)

    async def test_freeze_and_retire_are_idempotent_keyed_mutations(
        self, issuer, issue_command
    ) -> None:
        card = await issuer.issue_card(issue_command)
        frozen = await issuer.freeze_card(card.id, "freeze-1")
        replay = await issuer.freeze_card(card.id, "freeze-1")
        retired = await issuer.retire_card(card.id, "retire-1")
        retired_replay = await issuer.retire_card(card.id, "retire-1")

        assert frozen.state is CredentialState.LOCKED
        assert replay.state is CredentialState.LOCKED
        assert retired.state is CredentialState.RETIRED
        assert retired_replay.state is CredentialState.RETIRED

    @pytest.mark.parametrize("operation", ["freeze_card", "retire_card"])
    async def test_lifecycle_mutations_reject_missing_keys(
        self, issuer, issue_command, operation: str
    ) -> None:
        card = await issuer.issue_card(issue_command)

        with pytest.raises(MissingIdempotencyKeyError):
            await getattr(issuer, operation)(card.id, None)
