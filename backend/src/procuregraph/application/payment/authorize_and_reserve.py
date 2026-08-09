"""authorize_and_reserve: ONE transaction from policy re-check to reservation.

Global lock order (design/02 §7): mission → grant/agent authority → proposal →
pool accounts by UUID → attempt/credential/rail-op → ledger head. On allow the
reserve journal, grant reservation, and `reserved` state commit together; on
block or escalate NOTHING is reserved. This handler is also the escalation
re-entry target: a typed approval payload is validated and the FULL rule set
re-evaluated — approval never bypasses policy.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from procuregraph.application.payment.digests import merchant_amount_digest, request_digest
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.payment_transactions import (
    AuthorizeTransaction,
    AuthorizeTransactionFactory,
)
from procuregraph.application.ports.policy_evaluations import PolicyEvaluation
from procuregraph.application.ports.provider_doc_normalizer import TrustedProviderFacts
from procuregraph.domain.agents.events import SpendGrantRevoked
from procuregraph.domain.agents.grant import SpendGrant, effective_grant
from procuregraph.domain.agents.grant_reservation import GrantReservation
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.budget.events import FundsReserved
from procuregraph.domain.budget.pool import BudgetPool
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.policy.context import PolicyContext, RequestedCardScope
from procuregraph.domain.policy.engine import PolicyEngine
from procuregraph.domain.policy.verdict import Severity, Verdict, VerdictDecision
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AgentId, MissionId, PaymentId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class ApprovalPayload:
    """The ONLY accepted approval shape — a bare approved:true cannot exist."""

    mission_id: MissionId
    proposal_id: PaymentId
    proposal_version: int
    merchant_amount_digest: str
    approver: str
    decided_at: datetime


@dataclass(frozen=True)
class SpendClaims:
    """The proposal-side facts as transcribed — used only when no offer backs them."""

    merchant_id: str
    provider_category: str
    recurring_terms: bool = False
    requested_scope: RequestedCardScope | None = None


@dataclass(frozen=True)
class AuthorizeAndReserveCommand:
    mission_id: MissionId
    proposal_id: PaymentId
    agent_id: AgentId
    claims: SpendClaims
    flags: tuple[str, ...] = ()
    approval: ApprovalPayload | None = None


@dataclass(frozen=True)
class AuthorizeAndReserveResult:
    decision: VerdictDecision
    reserved: bool
    reasons: tuple[str, ...] = ()
    block_class: Severity | None = None
    replayed: bool = False
    approval_rejected: bool = False


@dataclass(frozen=True)
class _LockedFacts:
    """Everything acquired under the lock order that the branches read."""

    mandate: Mandate
    proposal: PaymentProposal
    pool: BudgetPool
    mission_grant: SpendGrant | None
    effective: SpendGrant | None
    agent_frozen: bool


@dataclass(frozen=True)
class AuthorizeAndReserve:
    """The atomic policy gate: no TOCTOU between the rule check and the reservation."""

    uow: AuthorizeTransactionFactory
    engine: PolicyEngine
    ids: IdGenerator
    clock: Clock
    publisher: EventPublisher
    policy_version: str
    policy_hash: str
    trusted_providers: Mapping[str, TrustedProviderFacts]
    scope_window_minutes: int = 20
    soft_approval_threshold: Money | None = None
    human_approval_categories: frozenset[str] = frozenset()

    async def execute(self, command: AuthorizeAndReserveCommand) -> AuthorizeAndReserveResult:
        async with self.uow() as uow:
            facts = await self._lock_facts(uow, command)
            if facts is None:
                return AuthorizeAndReserveResult(
                    decision=VerdictDecision.ALLOW, reserved=True, replayed=True
                )
            ctx = await self._context(uow, command, facts)
            if command.approval is not None:
                problem = self._approval_problem(command, facts.proposal, ctx.merchant_id)
                if problem is not None:
                    return AuthorizeAndReserveResult(
                        decision=VerdictDecision.ESCALATE,
                        reserved=False,
                        reasons=(problem,),
                        approval_rejected=True,
                    )
            verdict = self.engine.evaluate(ctx)
            await uow.proposals.append_policy_evaluation(
                self._evaluation(facts.proposal, ctx, verdict)
            )
            if verdict.decision is VerdictDecision.BLOCK:
                return await self._block(uow, command, facts, verdict, ctx)
            if verdict.decision is VerdictDecision.ESCALATE and command.approval is None:
                return await self._escalate(uow, command, facts.proposal, verdict, ctx.merchant_id)
            return await self._reserve(uow, command, facts, verdict)

    async def _lock_facts(
        self, uow: AuthorizeTransaction, command: AuthorizeAndReserveCommand
    ) -> _LockedFacts | None:
        """Acquire every row in the global lock order; None means already reserved."""
        mandate = await uow.mandates.get_for_update(command.mission_id)
        agent = await uow.agents.get(command.agent_id)
        mission_grant = await uow.grants.mission_grant_for_update(
            command.agent_id, command.mission_id
        )
        org_grant = await uow.grants.org_grant_for_update(command.agent_id)
        proposal = await uow.proposals.get_for_update(command.proposal_id)
        if proposal.state is ProposalState.RESERVED:
            return None
        pools = {pool.id: pool for pool in await uow.pools.with_accounts_locked(command.mission_id)}
        return _LockedFacts(
            mandate=mandate,
            proposal=proposal,
            pool=pools[proposal.pool_id],
            mission_grant=mission_grant,
            effective=effective_grant(mission_grant, org_grant),
            agent_frozen=agent.status is AgentStatus.FROZEN,
        )

    async def _context(
        self, uow: AuthorizeTransaction, command: AuthorizeAndReserveCommand, facts: _LockedFacts
    ) -> PolicyContext:
        proposal, effective = facts.proposal, facts.effective
        offer = await uow.offers.get(proposal.offer_id) if proposal.offer_id is not None else None
        selected = await uow.offers.selected_for_mission(command.mission_id)
        offer_catalog = self.trusted_providers.get(str(proposal.provider_id)) if offer else None
        selected_catalog = (
            self.trusted_providers.get(str(selected.provider_id)) if selected else None
        )
        purchase_task = await uow.tasks.purchase_task(command.mission_id)
        remaining_total: Money | None = None
        if effective is not None and effective.max_total is not None:
            reserved = await uow.grants.reserved_total(effective.id)
            remaining_total = effective.max_total - reserved
        catalog_problems: list[str] = []
        if offer is not None and offer_catalog is None:
            catalog_problems.append("provider_catalog_missing")
        if selected is not None and selected_catalog is None:
            catalog_problems.append("selected_provider_catalog_missing")
        merchant_id = (
            offer_catalog.merchant_id
            if offer_catalog is not None
            else command.claims.merchant_id
            if offer is None
            else ""
        )
        category = (
            offer_catalog.category
            if offer_catalog is not None
            else command.claims.provider_category
            if offer is None
            else ""
        )
        return PolicyContext(
            amount=proposal.amount,
            merchant_id=merchant_id,
            selected_merchant_id=selected_catalog.merchant_id if selected_catalog else "",
            provider_id=str(proposal.provider_id),
            selected_provider_id=str(selected.provider_id) if selected else "",
            provider_category=category,
            allowed_categories=facts.mandate.allowed_categories,
            proposal_task_id=proposal.task_id,
            purchase_task_id=purchase_task.id if purchase_task else None,
            remaining_pool=facts.pool.available_balance,
            available_balance=facts.pool.available_balance,
            grant_per_task_cap=effective.max_per_task if effective else None,
            grant_remaining_total=remaining_total,
            recurring_terms=offer.recurring_terms if offer else command.claims.recurring_terms,
            recurring_allowed=facts.mandate.recurring_purchase_allowed,
            requested_card_scope=command.claims.requested_scope,
            scope_window_minutes=self.scope_window_minutes,
            agent_frozen=facts.agent_frozen,
            grant_revoked=effective is None,
            mandate_problems=tuple(catalog_problems),
            flags=command.flags,
            soft_approval_threshold=self.soft_approval_threshold,
            human_approval_required=category in self.human_approval_categories,
        )

    def _evaluation(
        self, proposal: PaymentProposal, ctx: PolicyContext, verdict: Verdict
    ) -> PolicyEvaluation:
        digest = request_digest(
            {
                "amount_minor": ctx.amount.amount_minor,
                "currency": ctx.amount.currency,
                "merchant_id": ctx.merchant_id,
                "selected_merchant_id": ctx.selected_merchant_id,
                "provider_id": ctx.provider_id,
                "task_id": str(ctx.proposal_task_id),
                "purchase_task_id": str(ctx.purchase_task_id),
                "flags": list(ctx.flags),
            }
        )
        return PolicyEvaluation(
            id=self.ids.new_id(),
            proposal_id=proposal.id,
            proposal_version=proposal.version,
            policy_version=self.policy_version,
            policy_hash=self.policy_hash,
            input_digest=digest,
            verdict=verdict.decision,
            block_class=verdict.block_class,
            reasons=verdict.reasons,
            rule_results=verdict.rule_results,
        )

    async def _block(
        self,
        uow: AuthorizeTransaction,
        command: AuthorizeAndReserveCommand,
        facts: _LockedFacts,
        verdict: Verdict,
        ctx: PolicyContext,
    ) -> AuthorizeAndReserveResult:
        proposal, mission_grant = facts.proposal, facts.mission_grant
        proposal.block()
        revoked = False
        if verdict.revokes_authority and mission_grant is not None and mission_grant.is_active:
            mission_grant.revoke(self.clock.now())
            revoked = True
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type="policy.blocked",
                occurred_at=self.clock.now(),
                payment_id=proposal.id,
                payload={
                    "reasons": list(verdict.reasons),
                    "block_class": str(verdict.block_class),
                    "grant_revoked": revoked,
                    # The demo's headline claim — "within budget, so budget controls
                    # alone cannot save us" — is only checkable if the amount, the
                    # merchant and every rule verdict are IN the ledger row.
                    "amount_minor": ctx.amount.amount_minor,
                    "merchant": ctx.merchant_id,
                    "verdict": str(verdict.decision),
                    "rules": _rule_payload(verdict),
                },
            ),
        )
        await uow.commit()
        if revoked and mission_grant is not None:
            await self.publisher.publish((SpendGrantRevoked(command.agent_id, mission_grant.id),))
        return AuthorizeAndReserveResult(
            decision=VerdictDecision.BLOCK,
            reserved=False,
            reasons=verdict.reasons,
            block_class=verdict.block_class,
        )

    async def _escalate(
        self,
        uow: AuthorizeTransaction,
        command: AuthorizeAndReserveCommand,
        proposal: PaymentProposal,
        verdict: Verdict,
        merchant_id: str,
    ) -> AuthorizeAndReserveResult:
        if proposal.state is ProposalState.PROPOSED:
            proposal.escalate()
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type="policy.escalated",
                occurred_at=self.clock.now(),
                payment_id=proposal.id,
                payload={
                    "merchant_amount_digest": merchant_amount_digest(merchant_id, proposal.amount),
                    "proposal_version": proposal.version,
                    "triggers": list(verdict.reasons),
                },
            ),
        )
        await self._record_evaluated(uow, command, proposal, verdict)
        await uow.commit()
        return AuthorizeAndReserveResult(
            decision=VerdictDecision.ESCALATE, reserved=False, reasons=verdict.reasons
        )

    async def _record_evaluated(
        self,
        uow: AuthorizeTransaction,
        command: AuthorizeAndReserveCommand,
        proposal: PaymentProposal,
        verdict: Verdict,
    ) -> None:
        """Ledger the rule-by-rule verdict itself: the UI renders the checklist."""
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type="policy.evaluated",
                occurred_at=self.clock.now(),
                payment_id=proposal.id,
                payload={"verdict": str(verdict.decision), "rules": _rule_payload(verdict)},
            ),
        )

    def _approval_problem(
        self, command: AuthorizeAndReserveCommand, proposal: PaymentProposal, merchant_id: str
    ) -> str | None:
        approval = cast(ApprovalPayload, command.approval)
        expected = merchant_amount_digest(merchant_id, proposal.amount)
        checks = (
            (not approval.approver, "approvals must name the approver"),
            (
                not approval.merchant_amount_digest,
                "approvals must carry the merchant+amount digest",
            ),
            (
                approval.decided_at.tzinfo is None,
                "approvals must carry a timezone-aware timestamp",
            ),
            (approval.mission_id != command.mission_id, "approval belongs to another mission"),
            (approval.proposal_id != proposal.id, "approval belongs to another proposal"),
            (
                approval.proposal_version != proposal.version,
                "approval is stale: the proposal changed since",
            ),
            (
                approval.merchant_amount_digest != expected,
                "approval digest does not match merchant and amount",
            ),
        )
        for invalid, problem in checks:
            if invalid:
                return problem
        return None

    async def _reserve(
        self,
        uow: AuthorizeTransaction,
        command: AuthorizeAndReserveCommand,
        facts: _LockedFacts,
        verdict: Verdict,
    ) -> AuthorizeAndReserveResult:
        proposal, pool = facts.proposal, facts.pool
        # An allow verdict implies AgentAuthorityActive passed, so a grant exists;
        # the composition root must register that rule (STANDARD rule order).
        grant = cast(SpendGrant, facts.effective)
        proposal.allow()
        entry = pool.reserve(proposal.amount, f"reserve:{proposal.id}", proposal.id)
        await uow.pools.record_journal(entry)
        await uow.grants.add_reservation(
            GrantReservation(
                id=self.ids.new_id(),
                grant_id=grant.id,
                proposal_id=proposal.id,
                amount=proposal.amount,
            )
        )
        proposal.reserve()
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type="payment.authorized",
                occurred_at=self.clock.now(),
                payment_id=proposal.id,
                payload={
                    "amount_minor": proposal.amount.amount_minor,
                    "pool_id": str(pool.id),
                    "approved_by": command.approval.approver if command.approval else None,
                },
            ),
        )
        await self._record_evaluated(uow, command, proposal, verdict)
        await uow.ledger_head.append(
            command.mission_id,
            EventDraft(
                event_type="pool.reserved",
                occurred_at=self.clock.now(),
                payment_id=proposal.id,
                payload={
                    "pool_key": str(pool.kind),
                    "amount_minor": proposal.amount.amount_minor,
                },
            ),
        )
        await uow.commit()
        await self.publisher.publish(
            (FundsReserved(command.mission_id, pool.id, proposal.id, proposal.amount),)
        )
        return AuthorizeAndReserveResult(decision=VerdictDecision.ALLOW, reserved=True)


def _rule_payload(verdict: Verdict) -> list[JsonValue]:
    """Every rule that ran, as {name, result} — the frontend's RuleResult shape."""
    return [
        {"name": result.rule, "result": "fail" if result.reasons else "pass"}
        for result in verdict.rule_results
    ]
