"""Shared builders for payment-domain tests."""

from uuid import UUID

from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import (
    AttemptId,
    MissionId,
    PaymentId,
    PoolId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import Money

MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000c1"))
PROPOSAL_ID = PaymentId(UUID(int=0x77))
POOL = PoolId(UUID(int=0x10))
TASK = TaskId(UUID(int=0x20))
ATTEMPT = AttemptId(UUID(int=0x30))
PROVIDER = ProviderId("legacybatch")


def make_proposal(amount_minor: int = 1200, uid: int = 0x77) -> PaymentProposal:
    return PaymentProposal(
        id=PaymentId(UUID(int=uid)),
        mission_id=MISSION,
        pool_id=POOL,
        task_id=TASK,
        provider_id=PROVIDER,
        rail=Rail.RAIN_CARD,
        amount=Money(amount_minor, "USD"),
    )
