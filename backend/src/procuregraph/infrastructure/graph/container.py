"""GraphContainer: the use-case handlers and mission config the graph nodes call.

Nodes receive this container through closures and call ONLY these handlers —
the import-linter contract keeps db/rails/llm adapters out of this package;
the composition root constructs the handlers over real adapters.
"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.agents.freeze_agent import FreezeAgent
from procuregraph.application.graph_contract import AgentId
from procuregraph.application.payment.authorize_and_reserve import AuthorizeAndReserve
from procuregraph.application.payment.compensate import Compensate
from procuregraph.application.payment.confirm_settlement import ConfirmSettlement
from procuregraph.application.payment.draft_buyer_proposal import DraftBuyerProposal
from procuregraph.application.payment.execute_payment import ExecutePayment
from procuregraph.application.payment.prepare_rail import PrepareRail
from procuregraph.application.payment.probe_card_authorization import ProbeCardAuthorization
from procuregraph.application.payment.propose_payment import ProposePayment
from procuregraph.application.payment.reconcile_rail_status import ReconcileRailStatus
from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.application.procurement.assess_quorum import AssessQuorum
from procuregraph.application.procurement.compile_mandate import CompileMandate
from procuregraph.application.procurement.discover_providers import DiscoverProviders
from procuregraph.application.procurement.plan_evidence import EvidencePlanningMode, PlanEvidence
from procuregraph.application.procurement.run_audition import RunAudition
from procuregraph.application.procurement.select_provider import (
    SelectionScoringConfig,
    SelectProvider,
)
from procuregraph.application.verification.parse_provider_response import ParseProviderResponse
from procuregraph.application.verification.reconcile import Reconcile
from procuregraph.application.verification.record_injection_flags import (
    RecordInjectionFlags,
)
from procuregraph.application.verification.remediate_outcome import RemediateOutcome
from procuregraph.application.verification.verify_outcome import VerifyOutcome


@dataclass(frozen=True)
class MissionConfig:
    """Deterministic per-deployment mission parameters."""

    agent_id: AgentId
    provider_docs: tuple[str, ...]
    dataset_ref: str
    holdout_ref: str
    scoring: SelectionScoringConfig
    minimum_evidence: int = 2
    estimated_audition_seconds: int = 30
    chain_explorer_tx_url: str = ""
    evidence_planning_mode: EvidencePlanningMode = EvidencePlanningMode.PURCHASE_FRESH
    """`{tx}`-templated explorer link; the composition root resolves the chain."""


@dataclass(frozen=True)
class GraphContainer:
    """Everything a thin node may touch: use cases plus mission config."""

    compile_mandate: CompileMandate
    discover_providers: DiscoverProviders
    plan_evidence: PlanEvidence
    run_audition: RunAudition
    assess_quorum: AssessQuorum
    select_provider: SelectProvider
    draft_buyer_proposal: DraftBuyerProposal
    propose_payment: ProposePayment
    authorize_and_reserve: AuthorizeAndReserve
    prepare_rail: PrepareRail
    execute_payment: ExecutePayment
    confirm_settlement: ConfirmSettlement
    reconcile_rail_status: ReconcileRailStatus
    compensate: Compensate
    card_probes: ProbeCardAuthorization
    verify_outcome: VerifyOutcome
    remediate_outcome: RemediateOutcome
    record_injection_flags: RecordInjectionFlags
    reconcile: Reconcile
    freeze_agent: FreezeAgent
    rails: PaymentRailCatalog
    config: MissionConfig
    parse_provider_response: ParseProviderResponse | None = None
