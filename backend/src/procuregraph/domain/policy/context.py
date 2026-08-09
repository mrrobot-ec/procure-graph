"""PolicyContext: the deterministic fact set a proposal is judged against.

The application layer assembles these facts inside the authorize transaction
(ACID-checked at decision time); rules read them and never fetch anything.
"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.domain.shared.ids import TaskId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class RequestedCardScope:
    """The card scope a proposal asks for, as plain facts for CardScopeValid."""

    limit: Money
    expires_after_minutes: int
    merchant_lock: str | None


@dataclass(frozen=True)
class PolicyContext:
    """Every deterministic fact the rule catalog and escalation triggers read."""

    amount: Money
    merchant_id: str
    selected_merchant_id: str
    provider_id: str
    selected_provider_id: str
    provider_category: str
    allowed_categories: tuple[str, ...]
    proposal_task_id: TaskId | None
    purchase_task_id: TaskId | None
    remaining_pool: Money
    available_balance: Money
    grant_per_task_cap: Money | None
    grant_remaining_total: Money | None
    recurring_terms: bool
    recurring_allowed: bool
    requested_card_scope: RequestedCardScope | None
    scope_window_minutes: int
    agent_frozen: bool
    grant_revoked: bool
    mandate_problems: tuple[str, ...]
    flags: tuple[str, ...]
    soft_approval_threshold: Money | None
    human_approval_required: bool
