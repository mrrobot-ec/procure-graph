"""compile_mandate: LLM transcribes, the domain validates, pools are funded journally."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.mandate_compiler import (
    AMBIGUITIES_KEY,
    MANDATE_KEY,
    MISSING_FIELDS_KEY,
    MandateCompilerPort,
)
from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from procuregraph.domain.budget.account import Account, AccountKind
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.mandate.errors import InvalidMandateError, OverAllocationError
from procuregraph.domain.mandate.events import MandateCompiled, PoolsFunded
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AccountId, MissionId
from procuregraph.domain.shared.money import USD, Money


@dataclass(frozen=True)
class CompileMandateCommand:
    mission_id: MissionId
    nl_request: str | None


@dataclass(frozen=True)
class CompileMandateResult:
    mission_id: MissionId
    compiled: bool
    problems: tuple[str, ...] = ()
    budget: Money | None = None
    replayed: bool = False


_NO_MANDATE_PROBLEM = "mandate: the request could not be transcribed into an outcome contract"


def _labelled(envelope: Mapping[str, object], key: str, label: str) -> tuple[str, ...]:
    raw = envelope.get(key)
    if not isinstance(raw, list | tuple):
        return ()
    return tuple(f"{label}: {entry}" for entry in raw)


def _clarification_problems(envelope: Mapping[str, object]) -> tuple[str, ...]:
    """Turn the transcriber's clarification lists into rejection problems."""
    problems = _labelled(envelope, MISSING_FIELDS_KEY, "missing_field") + _labelled(
        envelope, AMBIGUITIES_KEY, "ambiguity"
    )
    return problems if problems else (_NO_MANDATE_PROBLEM,)


@dataclass(frozen=True)
class CompileMandate:
    """Compile the outcome contract and fund its pools in one transaction.

    Invariant: pool sums are re-derived by the domain; funding moves only via
    balanced allocate journals against the mission funding account.
    """

    uow: UnitOfWorkFactory
    compiler: MandateCompilerPort
    ids: IdGenerator
    clock: Clock
    publisher: EventPublisher

    async def execute(self, command: CompileMandateCommand) -> CompileMandateResult:
        async with self.uow() as uow:
            existing = await uow.mandates.get(command.mission_id)
            if existing is not None:
                return CompileMandateResult(
                    mission_id=command.mission_id,
                    compiled=True,
                    budget=existing.budget,
                    replayed=True,
                )
        if command.nl_request is None:
            return CompileMandateResult(
                mission_id=command.mission_id,
                compiled=False,
                problems=("persisted mission is missing",),
            )
        envelope = await self.compiler.compile(command.nl_request)
        async with self.uow() as uow:
            fields = envelope.get(MANDATE_KEY)
            if not isinstance(fields, Mapping):
                # A clarification, not a crash: the transcriber says which fields
                # it could not fill, and those become the rejection's problems.
                return CompileMandateResult(
                    mission_id=command.mission_id,
                    compiled=False,
                    problems=_clarification_problems(envelope),
                )
            try:
                mandate = Mandate.compile_from(command.mission_id, fields)
            except InvalidMandateError as error:
                return CompileMandateResult(
                    mission_id=command.mission_id, compiled=False, problems=error.problems
                )
            except OverAllocationError as error:
                return CompileMandateResult(
                    mission_id=command.mission_id, compiled=False, problems=(str(error),)
                )
            mandate.activate()
            funded = await self._fund_pools(uow, mandate)
            total_funded = sum((amount for _, amount in funded), Money.zero(USD))
            await self._record(uow, mandate, funded)
            await uow.commit()
        await self.publisher.publish(
            (
                MandateCompiled(command.mission_id, mandate.budget),
                PoolsFunded(command.mission_id, total_funded),
            )
        )
        return CompileMandateResult(
            mission_id=command.mission_id, compiled=True, budget=mandate.budget
        )

    async def _fund_pools(
        self, uow: UnitOfWork, mandate: Mandate
    ) -> tuple[tuple[PoolKind, Money], ...]:
        funding = Account(
            id=AccountId(self.ids.new_id()),
            mission_id=mandate.id,
            pool_id=None,
            kind=AccountKind.FUNDING,
            currency=USD,
        )
        await uow.mandates.add(mandate)
        await uow.pools.add_funding_account(funding)
        allocations = (
            (PoolKind.BENCHMARK, mandate.pool_benchmark),
            (PoolKind.PURCHASE, mandate.pool_purchase),
            (PoolKind.CONTINGENCY, mandate.pool_contingency),
        )
        funded: list[tuple[PoolKind, Money]] = []
        for kind, amount in allocations:
            pool = BudgetPool.open(self.ids, mandate.id, kind)
            await uow.pools.add(pool)
            if amount.is_positive:
                entry = pool.allocate(funding, amount, f"allocate:{mandate.id}:{kind}")
                await uow.pools.record_journal(entry)
                funded.append((kind, amount))
        return tuple(funded)

    async def _record(
        self, uow: UnitOfWork, mandate: Mandate, funded: tuple[tuple[PoolKind, Money], ...]
    ) -> None:
        now = self.clock.now()
        await uow.ledger_head.append(
            mandate.id,
            EventDraft(
                event_type="mission.created",
                occurred_at=now,
                payload={
                    "objective": mandate.objective,
                    "title": mandate.objective,
                    "total_budget_minor": mandate.budget.amount_minor,
                    "quality_floor_bp": mandate.minimum_quality.value,
                    "deadline_seconds": mandate.deadline_seconds,
                },
            ),
        )
        # The mandate is ACTIVE by the time this runs, so "running" is a state the
        # aggregate reached, not a label the ledger invents.
        await uow.ledger_head.append(
            mandate.id,
            EventDraft(
                event_type="mission.started",
                occurred_at=now,
                payload={"status": "running"},
            ),
        )
        # One public pool.allocated per funded pool: the frontend charts per-pool
        # amounts, and a single aggregate row cannot be split back apart.
        for kind, amount in funded:
            await uow.ledger_head.append(
                mandate.id,
                EventDraft(
                    event_type="pool.allocated",
                    occurred_at=now,
                    payload={"pool_key": str(kind), "amount_minor": amount.amount_minor},
                ),
            )
