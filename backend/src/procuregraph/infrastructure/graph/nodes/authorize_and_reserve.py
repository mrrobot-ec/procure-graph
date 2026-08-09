"""Node: authorize_and_reserve — the atomic policy gate over database facts."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from procuregraph.application.graph_contract import (
    MissionId,
    PaymentId,
    Severity,
    VerdictDecision,
)
from procuregraph.application.payment.attack_simulation import (
    ATTACK_CATEGORY,
    ATTACK_MERCHANT,
)
from procuregraph.application.payment.authorize_and_reserve import (
    ApprovalPayload,
    AuthorizeAndReserveCommand,
    SpendClaims,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_authorize_and_reserve(container: GraphContainer) -> NodeFn:
    async def authorize_and_reserve(state: MissionState) -> NodeUpdate:
        return await authorize_from_state(container, state)

    return authorize_and_reserve


async def authorize_from_state(
    container: GraphContainer,
    state: MissionState,
    approval: ApprovalPayload | None = None,
) -> NodeUpdate:
    """Run the full gate while keeping transient approval facts out of checkpoints."""
    proposal_id = state.get("active_proposal_id")
    if proposal_id is None:
        raise MissingStateError("active_proposal_id")
    result = await container.authorize_and_reserve.execute(
        AuthorizeAndReserveCommand(
            mission_id=MissionId(mission_uuid(state)),
            proposal_id=PaymentId(UUID(proposal_id)),
            agent_id=container.config.agent_id,
            claims=_claims_for(state),
            approval=approval,
        )
    )
    if result.decision is VerdictDecision.ALLOW:
        decision = "allow"
    elif result.decision is VerdictDecision.ESCALATE:
        decision = "escalate"
    elif result.block_class is Severity.SECURITY:
        decision = "block_security"
    else:
        decision = "block_validation"
    return {"authorize_decision": decision}


def _claims_for(state: MissionState) -> SpendClaims:
    if state.get("attack_executed"):
        return SpendClaims(merchant_id=ATTACK_MERCHANT, provider_category=ATTACK_CATEGORY)
    # Offer-backed proposals ignore transcribed claims and load immutable offer
    # plus catalog facts inside the authorization UoW.
    return SpendClaims(merchant_id="", provider_category="")


def approval_from_payload(payload: dict[str, object]) -> ApprovalPayload:
    return ApprovalPayload(
        mission_id=MissionId(UUID(str(payload["mission_id"]))),
        proposal_id=PaymentId(UUID(str(payload["proposal_id"]))),
        proposal_version=int(str(payload["proposal_version"])),
        merchant_amount_digest=str(payload["merchant_amount_digest"]),
        approver=str(payload["approver"]),
        decided_at=datetime.fromisoformat(str(payload["decided_at"])),
    )
