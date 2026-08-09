"""Policy test fixtures: the benign demo purchase context and the canonical rule order."""

from uuid import UUID

from procuregraph.domain.policy.context import PolicyContext, RequestedCardScope
from procuregraph.domain.policy.engine import PolicyRule
from procuregraph.domain.policy.rules import (
    agent_authority_active,
    card_scope_valid,
    mandate_complete,
    merchant_allowlisted,
    no_recurring,
    outside_mandate_scope,
    pool_has_funds,
    task_linked,
    within_envelope,
)
from procuregraph.domain.shared.ids import TaskId
from procuregraph.domain.shared.money import Money

PURCHASE_TASK = TaskId(UUID(int=0x20))

STANDARD_RULES: tuple[PolicyRule, ...] = (
    merchant_allowlisted.evaluate,
    within_envelope.evaluate,
    pool_has_funds.evaluate,
    outside_mandate_scope.evaluate,
    task_linked.evaluate,
    no_recurring.evaluate,
    card_scope_valid.evaluate,
    agent_authority_active.evaluate,
    mandate_complete.evaluate,
)


def usd(amount: int) -> Money:
    return Money(amount, "USD")


def make_context(**overrides: object) -> PolicyContext:
    """The benign beat-5 purchase: $12.00 at LegacyBatch, everything in order."""
    facts: dict[str, object] = {
        "amount": usd(1200),
        "merchant_id": "legacybatch",
        "selected_merchant_id": "legacybatch",
        "provider_id": "legacybatch",
        "selected_provider_id": "legacybatch",
        "provider_category": "ai_services",
        "allowed_categories": ("ai_services", "data_processing", "software"),
        "proposal_task_id": PURCHASE_TASK,
        "purchase_task_id": PURCHASE_TASK,
        "remaining_pool": usd(1800),
        "available_balance": usd(1800),
        "grant_per_task_cap": usd(2000),
        "grant_remaining_total": usd(2000),
        "recurring_terms": False,
        "recurring_allowed": False,
        "requested_card_scope": RequestedCardScope(
            limit=usd(1200), expires_after_minutes=20, merchant_lock="legacybatch"
        ),
        "scope_window_minutes": 20,
        "agent_frozen": False,
        "grant_revoked": False,
        "mandate_problems": (),
        "flags": (),
        "soft_approval_threshold": None,
        "human_approval_required": False,
    }
    facts.update(overrides)
    return PolicyContext(**facts)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
