"""Mission REST routes translating HTTP payloads to application commands."""

from __future__ import annotations

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from procuregraph.application.payment.authorize_and_reserve import ApprovalPayload
from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlPort,
    MissionControlResult,
)
from procuregraph.application.ports.mission_queries import MissionQueriesPort, MissionReadModel
from procuregraph.application.ports.mission_runner import (
    MissionRunDisposition,
    MissionRunnerPort,
)
from procuregraph.application.procurement.create_mission import (
    CreateMission,
    CreateMissionCommand,
    CreateMissionDisposition,
)
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.interfaces.api.openapi import error_responses
from procuregraph.interfaces.api.routers.dependencies import require_service
from procuregraph.interfaces.api.routers.errors import ApiError, ErrorEnvelopeRoute
from procuregraph.interfaces.api.schemas.errors import ErrorEnvelope
from procuregraph.interfaces.api.schemas.missions import (
    ApprovalRequest,
    AttackSimulationRequest,
    AttackSimulationResponse,
    MissionCreateRequest,
    MissionDecisionResponse,
    MissionResponse,
    RejectionRequest,
)

router = APIRouter(prefix="/missions", tags=["missions"], route_class=ErrorEnvelopeRoute)
ERRORS = error_responses(ErrorEnvelope, 404, 409, 422, 503)
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


def mission_creator(request: Request) -> CreateMission:
    return cast(CreateMission, require_service(request, "mission_creator"))


def mission_runner(request: Request) -> MissionRunnerPort:
    return cast(MissionRunnerPort, require_service(request, "mission_runner"))


def mission_control(request: Request) -> MissionControlPort:
    return cast(MissionControlPort, require_service(request, "mission_control"))


def mission_queries(request: Request) -> MissionQueriesPort:
    return cast(MissionQueriesPort, require_service(request, "mission_queries"))


@router.post(
    "",
    response_model=MissionResponse,
    status_code=201,
    responses=ERRORS,
)
async def create_mission(
    body: MissionCreateRequest,
    idempotency_key: IdempotencyKey,
    creator: Annotated[CreateMission, Depends(mission_creator)],
) -> MissionResponse:
    result = await creator.execute(CreateMissionCommand(body.nl_request, idempotency_key))
    if result.disposition in {
        CreateMissionDisposition.CREATED,
        CreateMissionDisposition.REPLAYED,
    }:
        if result.mission is None:
            raise RuntimeError("successful mission creation has no response")
        return _mission_response(result.mission)
    if result.disposition is CreateMissionDisposition.IN_PROGRESS:
        raise ApiError(409, "idempotency_in_progress", "mission creation is in progress")
    if result.disposition is CreateMissionDisposition.FINGERPRINT_MISMATCH:
        raise ApiError(
            422,
            "idempotency_fingerprint_mismatch",
            "idempotency key was reused with a different request",
        )
    raise ApiError(422, "invalid_mission", "; ".join(result.problems))


@router.post("/{mission_id}/run", response_model=MissionResponse, status_code=202, responses=ERRORS)
async def run_mission(
    mission_id: UUID,
    runner: Annotated[MissionRunnerPort, Depends(mission_runner)],
) -> MissionResponse:
    result = await runner.run(MissionId(mission_id))
    if result.disposition is MissionRunDisposition.ALREADY_RUNNING:
        raise ApiError(409, "mission_already_running", "mission already has an active run")
    if result.disposition is MissionRunDisposition.NOT_FOUND:
        raise ApiError(404, "mission_not_found", "mission was not found")
    if result.mission is None:
        raise RuntimeError("accepted mission run has no response")
    return _mission_response(result.mission)


@router.get("/{mission_id}", response_model=MissionResponse, responses=ERRORS)
async def get_mission(
    mission_id: UUID,
    queries: Annotated[MissionQueriesPort, Depends(mission_queries)],
) -> MissionResponse:
    mission = await queries.get(MissionId(mission_id))
    if mission is None:
        raise ApiError(404, "mission_not_found", "mission was not found")
    return _mission_response(mission)


@router.post("/{mission_id}/approve", response_model=MissionDecisionResponse, responses=ERRORS)
async def approve_mission(
    mission_id: UUID,
    body: ApprovalRequest,
    control: Annotated[MissionControlPort, Depends(mission_control)],
) -> MissionDecisionResponse:
    payload = _approval_payload(mission_id, body)
    await _accepted_control(await control.approve(MissionId(mission_id), payload))
    return MissionDecisionResponse(
        mission_id=mission_id, proposal_id=body.proposal_id, decision="approved"
    )


@router.post("/{mission_id}/reject", response_model=MissionDecisionResponse, responses=ERRORS)
async def reject_mission(
    mission_id: UUID,
    body: RejectionRequest,
    control: Annotated[MissionControlPort, Depends(mission_control)],
) -> MissionDecisionResponse:
    payload = ApprovalPayload(
        MissionId(mission_id),
        PaymentId(body.proposal_id),
        body.proposal_version,
        body.merchant_amount_digest,
        body.approver,
        body.decided_at,
    )
    await _accepted_control(await control.reject(MissionId(mission_id), payload))
    return MissionDecisionResponse(
        mission_id=mission_id, proposal_id=body.proposal_id, decision="rejected"
    )


@router.post(
    "/{mission_id}/attack-simulation",
    response_model=AttackSimulationResponse,
    responses=ERRORS,
)
async def set_attack_simulation(
    mission_id: UUID,
    body: AttackSimulationRequest,
    control: Annotated[MissionControlPort, Depends(mission_control)],
) -> AttackSimulationResponse:
    result = await control.set_attack_simulation(MissionId(mission_id), body.enabled)
    await _accepted_control(result)
    return AttackSimulationResponse(mission_id=mission_id, enabled=body.enabled)


def _mission_response(mission: MissionReadModel) -> MissionResponse:
    return MissionResponse.model_validate(mission)


def _approval_payload(mission_id: UUID, body: ApprovalRequest) -> ApprovalPayload:
    return ApprovalPayload(
        MissionId(mission_id),
        PaymentId(body.proposal_id),
        body.proposal_version,
        body.merchant_amount_digest,
        body.approver,
        body.decided_at,
    )


async def _accepted_control(result: MissionControlResult) -> None:
    if result.disposition is MissionControlDisposition.NOT_FOUND:
        raise ApiError(404, "mission_not_found", "mission was not found")
    if result.disposition is MissionControlDisposition.CONFLICT:
        raise ApiError(409, "mission_conflict", "mission state refuses this operation")
