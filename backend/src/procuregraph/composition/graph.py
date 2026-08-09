"""Mission-graph use-case assembly and deterministic catalogs."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from procuregraph.application.agents.freeze_agent import FreezeAgent
from procuregraph.application.payment.authorize_and_reserve import AuthorizeAndReserve
from procuregraph.application.payment.compensate import Compensate
from procuregraph.application.payment.confirm_settlement import ConfirmSettlement
from procuregraph.application.payment.draft_buyer_proposal import DraftBuyerProposal
from procuregraph.application.payment.execute_payment import ExecutePayment
from procuregraph.application.payment.prepare_rail import PrepareRail
from procuregraph.application.payment.propose_payment import ProposePayment
from procuregraph.application.payment.reconcile_rail_status import ReconcileRailStatus
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.provider_doc_normalizer import TrustedProviderFacts
from procuregraph.application.ports.provider_evidence_queries import (
    ProviderEvidenceQueriesPort,
)
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.application.procurement.assess_quorum import AssessQuorum
from procuregraph.application.procurement.compile_mandate import CompileMandate
from procuregraph.application.procurement.discover_providers import DiscoverProviders
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.application.procurement.plan_evidence import EvidencePlanningMode, PlanEvidence
from procuregraph.application.procurement.run_audition import RunAudition
from procuregraph.application.procurement.select_provider import (
    SelectionScoringConfig,
    SelectProvider,
)
from procuregraph.application.verification.parse_provider_response import ParseProviderResponse
from procuregraph.application.verification.reconcile import Reconcile
from procuregraph.application.verification.record_injection_flags import RecordInjectionFlags
from procuregraph.application.verification.remediate_outcome import RemediateOutcome
from procuregraph.application.verification.verify_outcome import VerifyOutcome
from procuregraph.composition.rails import RailBundle
from procuregraph.composition.settings import Settings
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.policy.engine import PolicyEngine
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
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.terms import Provenance, RateCoefficient
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.graph.container import GraphContainer, MissionConfig
from procuregraph.infrastructure.llm.port_binding import (
    LlmBuyerProposal,
    LlmBuyerResponseParser,
    LlmMandateCompiler,
    LlmOutcomeVerifier,
    LlmProviderDocNormalizer,
)
from procuregraph.infrastructure.llm.structured import StructuredLLM
from procuregraph.infrastructure.rails.http_audition import HttpAuditionRunner
from procuregraph.infrastructure.rails.x402.receipt import EXPLORER_BASE_URL
from procuregraph.infrastructure.seeds.catalog import OFFER_FACTS, PROVIDERS, scoring_policy
from procuregraph.infrastructure.seeds.hidden_sets import FileHiddenSets

DATASET_REF: Final = "audition-set-v1"
HOLDOUT_REF: Final = "holdout-v1"
SCOPE_WINDOW_MINUTES: Final = 20
POLICY_VERSION: Final = "policy-v1-demo"


@dataclass(frozen=True)
class GraphBundle:
    container: GraphContainer
    compile_mandate: CompileMandate
    freeze_agent: FreezeAgent


@dataclass(frozen=True)
class GraphAssemblyContext:
    settings: Settings
    uow: UnitOfWorkFactory
    rails: RailBundle
    llm: StructuredLLM
    auditions: HttpAuditionRunner
    hidden_sets: FileHiddenSets
    ids: IdGenerator
    clock: Clock
    publisher: EventPublisher
    provider_evidence: ProviderEvidenceQueriesPort


def build_graph_capability(context: GraphAssemblyContext) -> GraphBundle:
    settings = context.settings
    uow = context.uow
    rails = context.rails
    llm = context.llm
    auditions = context.auditions
    hidden_sets = context.hidden_sets
    ids = context.ids
    clock = context.clock
    publisher = context.publisher
    trusted_providers = _trusted_provider_facts(settings.environ)
    reuse_policy = EvidenceReusePolicy()
    compile_mandate = CompileMandate(
        uow=uow,
        compiler=LlmMandateCompiler(llm, settings.schema_root),
        ids=ids,
        clock=clock,
        publisher=publisher,
    )
    confirm = ConfirmSettlement(
        uow=uow,
        cards=rails.card,
        rails=rails.catalog,
        ids=ids,
        clock=clock,
        publisher=publisher,
    )
    compensate = Compensate(
        uow=uow,
        cards=rails.compensation_card,
        ids=ids,
        clock=clock,
        publisher=publisher,
        rollbacks=rails.card_rollback,
    )
    freeze_agent = FreezeAgent(uow=uow, clock=clock, publisher=publisher)
    container = GraphContainer(
        compile_mandate=compile_mandate,
        discover_providers=DiscoverProviders(
            uow=uow,
            normalizer=LlmProviderDocNormalizer(
                llm,
                settings.schema_root,
                trusted_providers,
            ),
            ids=ids,
            clock=clock,
        ),
        plan_evidence=PlanEvidence(
            uow=uow,
            clock=clock,
            provider_evidence=context.provider_evidence,
            reuse_policy=reuse_policy,
        ),
        run_audition=RunAudition(
            uow=uow,
            x402=rails.x402,
            runner=auditions,
            hidden_sets=hidden_sets,
            ids=ids,
            clock=clock,
        ),
        assess_quorum=AssessQuorum(uow=uow, clock=clock),
        select_provider=SelectProvider(
            uow=uow,
            ids=ids,
            clock=clock,
            provider_evidence=context.provider_evidence,
            reuse_policy=reuse_policy,
        ),
        draft_buyer_proposal=DraftBuyerProposal(
            uow=uow,
            buyer=(LlmBuyerProposal(llm, settings.schema_root) if settings.llm_is_live else None),
            scope_window_minutes=SCOPE_WINDOW_MINUTES,
        ),
        propose_payment=ProposePayment(uow=uow, clock=clock, publisher=publisher),
        authorize_and_reserve=AuthorizeAndReserve(
            uow=uow,
            engine=_policy_engine(),
            ids=ids,
            clock=clock,
            publisher=publisher,
            policy_version=POLICY_VERSION,
            policy_hash=scoring_policy().content_hash,
            trusted_providers=trusted_providers,
            scope_window_minutes=SCOPE_WINDOW_MINUTES,
        ),
        prepare_rail=PrepareRail(uow=uow, rails=rails.catalog, ids=ids, clock=clock),
        execute_payment=ExecutePayment(uow=uow, rails=rails.catalog, ids=ids, clock=clock),
        confirm_settlement=confirm,
        reconcile_rail_status=ReconcileRailStatus(
            uow=uow,
            rails=rails.catalog,
            confirm=confirm,
            compensate=compensate,
            ids=ids,
            clock=clock,
            publisher=publisher,
            cards=rails.card,
        ),
        compensate=compensate,
        card_probes=rails.card_probes,
        verify_outcome=VerifyOutcome(
            uow=uow,
            runner=auditions,
            hidden_sets=hidden_sets,
            clock=clock,
            explainer=(
                LlmOutcomeVerifier(llm, settings.schema_root) if settings.llm_is_live else None
            ),
        ),
        remediate_outcome=RemediateOutcome(uow=uow, clock=clock),
        record_injection_flags=RecordInjectionFlags(uow=uow, clock=clock),
        reconcile=Reconcile(uow=uow, clock=clock, publisher=publisher),
        freeze_agent=freeze_agent,
        rails=rails.catalog,
        config=_mission_config(settings),
        parse_provider_response=(
            ParseProviderResponse(
                uow=uow,
                parser=LlmBuyerResponseParser(llm, settings.schema_root),
            )
            if settings.llm_is_live or settings.rain_is_scoped_sandbox
            else None
        ),
    )
    return GraphBundle(container, compile_mandate, freeze_agent)


def _policy_engine() -> PolicyEngine:
    return PolicyEngine(
        rules=(
            merchant_allowlisted.evaluate,
            within_envelope.evaluate,
            pool_has_funds.evaluate,
            outside_mandate_scope.evaluate,
            task_linked.evaluate,
            no_recurring.evaluate,
            card_scope_valid.evaluate,
            agent_authority_active.evaluate,
            mandate_complete.evaluate,
        )
    )


def _mission_config(settings: Settings) -> MissionConfig:
    return MissionConfig(
        agent_id=settings.demo_agent_id,
        provider_docs=_provider_docs(settings.environ),
        dataset_ref=DATASET_REF,
        holdout_ref=HOLDOUT_REF,
        scoring=_scoring_config(),
        chain_explorer_tx_url=f"{EXPLORER_BASE_URL}/{{tx}}",
        evidence_planning_mode=EvidencePlanningMode.PURCHASE_FRESH,
    )


def _trusted_provider_facts(
    environ: Mapping[str, str],
) -> Mapping[str, TrustedProviderFacts]:
    facts = {fact.provider_id: fact for fact in OFFER_FACTS}
    return MappingProxyType(
        {
            seed.provider_id: TrustedProviderFacts(
                merchant_id=facts[seed.provider_id].merchant_id,
                merchant_name=facts[seed.provider_id].merchant_name,
                category=seed.category,
                rail=Rail(seed.rail),
                endpoint_url=seed.endpoint(environ),
                trial_endpoint_url=seed.trial_endpoint(environ),
                price_minor=facts[seed.provider_id].price_minor,
                audition_price_minor=facts[seed.provider_id].audition_price_minor or 0,
            )
            for seed in PROVIDERS
        }
    )


def _provider_docs(environ: Mapping[str, str]) -> tuple[str, ...]:
    facts = {fact.provider_id: fact for fact in OFFER_FACTS}
    return tuple(
        json.dumps(
            {
                "provider": seed.name,
                "endpoint": seed.endpoint(environ),
                "trial_endpoint": seed.trial_endpoint(environ),
                "rail": seed.rail,
                "category": seed.category,
                "pricing": f"${facts[seed.provider_id].price_minor / 100:.2f} per batch",
                "price_minor": facts[seed.provider_id].price_minor,
                "audition_price_minor": facts[seed.provider_id].audition_price_minor,
                "claimed_quality": f"{facts[seed.provider_id].claimed_quality_bp / 100:.2f}%",
                "claimed_quality_bp": facts[seed.provider_id].claimed_quality_bp,
            },
            sort_keys=True,
        )
        for seed in PROVIDERS
        if seed.provider_id in facts
    )


def _scoring_config() -> SelectionScoringConfig:
    return SelectionScoringConfig(
        policy=scoring_policy(),
        drift_by_class={
            EvidenceClass.MEASURED_PRODUCTION: RateCoefficient(
                BasisPoints(100), Provenance.HISTORICAL_VERIFIED_OUTCOMES
            ),
            EvidenceClass.MEASURED_TRIAL: RateCoefficient(
                BasisPoints(250), Provenance.COLD_START_DEFAULT
            ),
            EvidenceClass.PROVIDER_CLAIM: RateCoefficient(BasisPoints(1000), Provenance.ORG_POLICY),
        },
    )
