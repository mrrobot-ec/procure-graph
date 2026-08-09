"""Shared fixtures for mandate-domain tests: the locked demo payload (product spec §4)."""

from uuid import UUID

from procuregraph.domain.shared.ids import MissionId

MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000b1"))


def demo_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "objective": "process_support_ticket_batch",
        "quantity": 1000,
        "minimum_quality_bp": 9500,
        "deadline_seconds": 300,
        "total_budget_minor": 2000,
        "pool_benchmark_minor": 100,
        "pool_purchase_minor": 1800,
        "pool_contingency_minor": 100,
        "allowed_categories": ["ai_services", "data_processing", "software"],
        "recurring_purchase_allowed": False,
        "expires_after_minutes": 20,
    }
    payload.update(overrides)
    return payload
