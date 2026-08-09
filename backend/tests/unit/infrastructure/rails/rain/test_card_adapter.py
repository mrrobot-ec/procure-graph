"""RainCardAdapter binds issuer, lifecycle, and query application ports."""

from unittest.mock import AsyncMock

import pytest

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.application.ports.card_rollback import (
    CardRollbackQuery,
    CardRollbackRequest,
    CardRollbackState,
)
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.application.ports.errors import CardRailError
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.card_adapter import RainCardAdapter
from procuregraph.infrastructure.rails.rain.decision import AuthorizationRequest
from procuregraph.infrastructure.rails.rain.errors import CardNotFoundError


def application_request(currency: str = "USD") -> IssueCardRequest:
    return IssueCardRequest(
        scope=CardScope(
            merchant_lock="mock-legacybatch",
            limit=Money(1_200, currency),
            expires_after_minutes=20,
        ),
        display_name="proposal-1",
        idempotency_key="issue-1",
    )


async def test_issue_lifecycle_and_replay_bindings(issuer, clock) -> None:
    adapter = RainCardAdapter(issuer, clock)

    issued = await adapter.issue_card(application_request())
    replay = await adapter.issue_card(application_request())
    await adapter.freeze_card(issued.card_ref, "freeze-1")
    assert (await issuer.get_card(issued.card_ref)).state is CredentialState.LOCKED
    await adapter.retire_card(issued.card_ref, "retire-1")

    assert replay == issued
    assert (await issuer.get_card(issued.card_ref)).state is CredentialState.RETIRED
    assert await adapter.card_state(issued.card_ref) is CredentialState.RETIRED


async def test_non_usd_issue_is_rejected(issuer, clock) -> None:
    adapter = RainCardAdapter(issuer, clock)
    with pytest.raises(ValueError, match="USD"):
        await adapter.issue_card(application_request("EUR"))


async def test_transaction_query_maps_application_record(issuer, clock) -> None:
    adapter = RainCardAdapter(issuer, clock)
    issued = await adapter.issue_card(application_request())
    transaction = await issuer.simulate_authorization(
        AuthorizationRequest(
            issued.card_ref,
            "mock-legacybatch",
            "LegacyBatch Inc",
            "5734",
            1_200,
        )
    )

    records = await adapter.list_transactions(issued.card_ref, CardAuthStatus.PENDING)
    declined = await adapter.list_transactions(issued.card_ref, CardAuthStatus.DECLINED)

    assert len(records) == 1
    assert records[0].auth_id == transaction.id
    assert records[0].merchant_id == "mock-legacybatch"
    assert records[0].amount_minor == 1_200
    assert records[0].status == "pending"
    assert declined == ()


async def test_every_neutral_status_is_queryable_at_the_issuer(issuer, clock) -> None:
    """Each neutral status maps to a vendor state the mock issuer accepts."""
    adapter = RainCardAdapter(issuer, clock)
    issued = await adapter.issue_card(application_request())

    for status in CardAuthStatus:
        records = await adapter.list_transactions(issued.card_ref, status)

        assert records == ()


async def test_settled_status_no_longer_raises(issuer, clock) -> None:
    """Wave-2 finding 17: this call used to raise ValueError on 'settled'."""
    adapter = RainCardAdapter(issuer, clock)
    issued = await adapter.issue_card(application_request())
    transaction = await issuer.simulate_authorization(
        AuthorizationRequest(issued.card_ref, "mock-legacybatch", "LegacyBatch Inc", "5734", 1_200)
    )
    await issuer.complete_transaction(transaction.id)

    settled = await adapter.list_transactions(issued.card_ref, CardAuthStatus.SETTLED)

    assert [record.auth_id for record in settled] == [transaction.id]
    assert settled[0].status is CardAuthStatus.SETTLED


async def test_find_issued_card_replays_a_prior_claim(issuer, clock) -> None:
    adapter = RainCardAdapter(issuer, clock)
    request = application_request()
    issued = await adapter.issue_card(request)

    found = await adapter.find_issued_card(request.idempotency_key)

    assert found is not None
    assert found.card_ref == issued.card_ref


async def test_find_issued_card_reports_an_unlanded_claim(issuer, clock) -> None:
    adapter = RainCardAdapter(issuer, clock)

    assert await adapter.find_issued_card("issue:never-landed") is None


@pytest.mark.parametrize(
    ("issuer_method", "adapter_call"),
    [
        ("issue_card", lambda adapter: adapter.issue_card(application_request())),
        ("retire_card", lambda adapter: adapter.retire_card("missing", "retire-1")),
        ("find_card_by_issue_key", lambda adapter: adapter.find_issued_card("missing")),
    ],
)
async def test_vendor_failures_are_translated_at_every_card_port_boundary(
    issuer, clock, monkeypatch: pytest.MonkeyPatch, issuer_method: str, adapter_call
) -> None:
    monkeypatch.setattr(
        issuer,
        issuer_method,
        AsyncMock(side_effect=CardNotFoundError("vendor detail")),
    )

    with pytest.raises(CardRailError) as caught:
        await adapter_call(RainCardAdapter(issuer, clock))

    assert isinstance(caught.value.__cause__, CardNotFoundError)


async def test_card_state_vendor_failure_is_translated(issuer, clock, monkeypatch) -> None:
    monkeypatch.setattr(issuer, "get_card", AsyncMock(side_effect=CardNotFoundError("missing")))

    with pytest.raises(CardRailError) as caught:
        await RainCardAdapter(issuer, clock).card_state("missing")

    assert isinstance(caught.value.__cause__, CardNotFoundError)


async def test_explicit_mock_rollback_ports_query_reverse_and_refund(issuer, clock) -> None:
    adapter = RainCardAdapter(issuer, clock)
    issued = await adapter.issue_card(application_request())
    query = CardRollbackQuery(issued.card_ref, None, "mock-legacybatch", Money(1_200, "USD"))
    assert (await adapter.inspect(query)).state is CardRollbackState.NOT_FOUND

    pending = await issuer.simulate_authorization(
        AuthorizationRequest(
            issued.card_ref,
            "mock-legacybatch",
            "LegacyBatch Inc",
            "5734",
            1_200,
        )
    )
    keyed = CardRollbackQuery(issued.card_ref, pending.id, "mock-legacybatch", Money(1_200, "USD"))
    reversed_result = await adapter.reverse(CardRollbackRequest(keyed, "reverse:key"))
    assert reversed_result.state is CardRollbackState.REVERSED
    assert (await adapter.reverse(CardRollbackRequest(keyed, "reverse:key"))) == reversed_result
    assert (
        await adapter.refund(CardRollbackRequest(keyed, "refund:wrong-state"))
    ).state is CardRollbackState.UNKNOWN

    settled = await issuer.simulate_authorization(
        AuthorizationRequest(
            issued.card_ref,
            "mock-legacybatch",
            "LegacyBatch Inc",
            "5734",
            1_200,
        )
    )
    await issuer.complete_transaction(settled.id)
    settled_query = CardRollbackQuery(
        issued.card_ref, settled.id, "mock-legacybatch", Money(1_200, "USD")
    )
    refunded = await adapter.refund(CardRollbackRequest(settled_query, "refund:key"))
    assert refunded.state is CardRollbackState.REFUNDED
    assert await adapter.refund(CardRollbackRequest(settled_query, "refund:key")) == refunded
    assert (
        await adapter.reverse(CardRollbackRequest(settled_query, "reverse:wrong-state"))
    ).state is CardRollbackState.UNKNOWN


async def test_mock_rollback_fails_closed_on_ambiguity_and_vendor_errors(
    issuer, clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = RainCardAdapter(issuer, clock)
    issued = await adapter.issue_card(application_request())
    for _ in range(2):
        await issuer.simulate_authorization(
            AuthorizationRequest(
                issued.card_ref,
                "mock-legacybatch",
                "LegacyBatch Inc",
                "5734",
                1_200,
            )
        )
    query = CardRollbackQuery(issued.card_ref, None, "mock-legacybatch", Money(1_200, "USD"))
    assert (await adapter.inspect(query)).state is CardRollbackState.UNKNOWN

    monkeypatch.setattr(
        issuer,
        "list_transactions",
        AsyncMock(side_effect=CardNotFoundError("vendor detail")),
    )
    with pytest.raises(CardRailError, match="rollback query"):
        await adapter.inspect(query)

    keyed = CardRollbackQuery(issued.card_ref, "tx", "mock-legacybatch", Money(1_200, "USD"))
    monkeypatch.setattr(
        adapter,
        "inspect",
        AsyncMock(
            return_value=type(
                "Result", (), {"state": CardRollbackState.PENDING, "transaction_id": "tx"}
            )()
        ),
    )
    monkeypatch.setattr(
        issuer,
        "reverse_transaction",
        AsyncMock(side_effect=CardNotFoundError("vendor detail")),
    )
    with pytest.raises(CardRailError, match="reversal failed"):
        await adapter.reverse(CardRollbackRequest(keyed, "reverse:key"))

    monkeypatch.setattr(
        adapter,
        "inspect",
        AsyncMock(
            return_value=type(
                "Result",
                (),
                {"state": CardRollbackState.SETTLED, "transaction_id": "tx"},
            )()
        ),
    )
    monkeypatch.setattr(
        issuer,
        "refund_transaction",
        AsyncMock(side_effect=CardNotFoundError("vendor detail")),
    )
    with pytest.raises(CardRailError, match="refund failed"):
        await adapter.refund(CardRollbackRequest(keyed, "refund:key"))
