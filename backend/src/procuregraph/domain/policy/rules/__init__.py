"""One file per rule — the OCP extension point; the composition root registers them."""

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

__all__ = [
    "agent_authority_active",
    "card_scope_valid",
    "mandate_complete",
    "merchant_allowlisted",
    "no_recurring",
    "outside_mandate_scope",
    "pool_has_funds",
    "task_linked",
    "within_envelope",
]
