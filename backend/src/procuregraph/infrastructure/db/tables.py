"""Composed SQLAlchemy table catalog, split by aggregate ownership."""

from procuregraph.infrastructure.db.agent_tables import (
    agent_definitions,
    grant_reservations,
    prompt_versions,
    spend_grants,
)
from procuregraph.infrastructure.db.budget_tables import (
    accounts,
    budget_pools,
    journal_lines,
    journals,
)
from procuregraph.infrastructure.db.event_tables import events, ledger_heads, mission_narrations
from procuregraph.infrastructure.db.mandate_tables import (
    evidence_plans,
    mandates,
    outcome_verifications,
    procurement_tasks,
    selection_decisions,
)
from procuregraph.infrastructure.db.operational_tables import idempotency_keys, rain_webhook_events
from procuregraph.infrastructure.db.payment_tables import (
    approval_decisions,
    credentials,
    payment_attempts,
    payment_proposals,
    payment_receipts,
    policy_evaluations,
    provider_response_artifacts,
    rail_operations,
    reconciliation_cases,
    reconciliation_jobs,
)
from procuregraph.infrastructure.db.provider_tables import auditions, provider_offers, providers
from procuregraph.infrastructure.db.schema import metadata

__all__ = [
    "accounts",
    "agent_definitions",
    "approval_decisions",
    "auditions",
    "budget_pools",
    "credentials",
    "events",
    "evidence_plans",
    "grant_reservations",
    "idempotency_keys",
    "journal_lines",
    "journals",
    "ledger_heads",
    "mandates",
    "metadata",
    "mission_narrations",
    "outcome_verifications",
    "payment_attempts",
    "payment_proposals",
    "payment_receipts",
    "policy_evaluations",
    "procurement_tasks",
    "prompt_versions",
    "provider_offers",
    "provider_response_artifacts",
    "providers",
    "rail_operations",
    "rain_webhook_events",
    "reconciliation_cases",
    "reconciliation_jobs",
    "selection_decisions",
    "spend_grants",
]
