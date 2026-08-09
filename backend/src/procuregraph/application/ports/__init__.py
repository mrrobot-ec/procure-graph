"""Consumer-driven ports: one protocol per file (design/07 §4)."""

from procuregraph.application.ports.agent_editor import AgentEdit, AgentEditorPort
from procuregraph.application.ports.agent_queries import (
    AgentQueriesPort,
    AgentReadModel,
    EvaluationProgressReadModel,
    EvaluationStatus,
)
from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    AuditionMeasurement,
    AuditionRun,
    AuditionRunnerPort,
    InvocationFailure,
    labels_from_results,
)
from procuregraph.application.ports.buyer_proposal import (
    BuyerProposalContext,
    BuyerProposalCoordinates,
    BuyerProposalDecision,
    BuyerProposalPort,
)
from procuregraph.application.ports.card_issuance import (
    CardIssuancePort,
    IssueCardRequest,
    IssuedCard,
)
from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from procuregraph.application.ports.card_transactions_query import (
    CardTransaction,
    CardTransactionsQueryPort,
)
from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.hidden_sets import (
    HiddenSetPort,
    HiddenTicket,
    UnknownHiddenSetError,
)
from procuregraph.application.ports.ledger_queries import (
    JournalReadModel,
    LedgerEventPage,
    LedgerEventReadModel,
    LedgerQueriesPort,
    LedgerSummaryReadModel,
    ReconciliationReadModel,
)
from procuregraph.application.ports.mandate_compiler import MandateCompilerPort
from procuregraph.application.ports.merchant_auth_simulator import (
    AuthorizationResult,
    MerchantAuthSimulatorPort,
)
from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlPort,
    MissionControlResult,
)
from procuregraph.application.ports.mission_idempotency import (
    MissionClaimDisposition,
    MissionCreationClaim,
    MissionCreationIdempotencyPort,
)
from procuregraph.application.ports.mission_queries import MissionQueriesPort, MissionReadModel
from procuregraph.application.ports.mission_runner import (
    MissionRunDisposition,
    MissionRunnerPort,
    MissionRunResult,
)
from procuregraph.application.ports.prompt_generator import (
    CandidateSections,
    PromptGeneratorPort,
    PromptSpec,
)
from procuregraph.application.ports.prompt_queries import (
    EvalReportReadModel,
    PromptQueriesPort,
    PromptVersionReadModel,
)
from procuregraph.application.ports.provider_doc_normalizer import (
    ProviderCandidate,
    ProviderDocNormalizerPort,
    ProviderIdentityMismatch,
    ProviderIdentityRejection,
    ProviderMoneyNormalization,
    ProviderNormalization,
    TrustedProviderFacts,
)
from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    ProviderEvidenceQueriesPort,
    ReusableAuditionEvidence,
    ReusableEvidenceQuery,
    ReusableEvidenceSet,
    VerificationEventProof,
)
from procuregraph.application.ports.provider_queries import (
    OfferReadModel,
    PricingModel,
    ProviderQueriesPort,
    ProviderReadModel,
)
from procuregraph.application.ports.rain_webhook_verifier import (
    RainWebhookVerifierPort,
    WebhookAttemptTransition,
    WebhookEvent,
)
from procuregraph.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory
from procuregraph.application.ports.webhook_inbox import (
    InboxClaim,
    InboxDisposition,
    WebhookAttemptTransitionsPort,
    WebhookInboxPort,
)
from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
    X402PaymentPort,
)
from procuregraph.application.ports.x402_status import (
    SettlementReport,
    SettlementStatus,
    X402StatusPort,
)
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator

__all__ = [
    "AgentEdit",
    "AgentEditorPort",
    "AgentQueriesPort",
    "AgentReadModel",
    "AuditionEventProof",
    "AuditionLabels",
    "AuditionMeasurement",
    "AuditionRun",
    "AuditionRunnerPort",
    "AuthorizationResult",
    "BuyerProposalContext",
    "BuyerProposalCoordinates",
    "BuyerProposalDecision",
    "BuyerProposalPort",
    "CandidateSections",
    "CardIssuancePort",
    "CardLifecyclePort",
    "CardTransaction",
    "CardTransactionsQueryPort",
    "Clock",
    "EvalReportReadModel",
    "EvaluationProgressReadModel",
    "EvaluationStatus",
    "EventPublisher",
    "HiddenSetPort",
    "HiddenTicket",
    "IdGenerator",
    "InboxClaim",
    "InboxDisposition",
    "InvocationFailure",
    "IssueCardRequest",
    "IssuedCard",
    "JournalReadModel",
    "LedgerEventPage",
    "LedgerEventReadModel",
    "LedgerQueriesPort",
    "LedgerSummaryReadModel",
    "MandateCompilerPort",
    "MerchantAuthSimulatorPort",
    "MissionClaimDisposition",
    "MissionControlDisposition",
    "MissionControlPort",
    "MissionControlResult",
    "MissionCreationClaim",
    "MissionCreationIdempotencyPort",
    "MissionQueriesPort",
    "MissionReadModel",
    "MissionRunDisposition",
    "MissionRunResult",
    "MissionRunnerPort",
    "OfferReadModel",
    "PaymentFailure",
    "PaymentRequest",
    "PricingModel",
    "PromptGeneratorPort",
    "PromptQueriesPort",
    "PromptSpec",
    "PromptVersionReadModel",
    "ProviderCandidate",
    "ProviderDocNormalizerPort",
    "ProviderEvidenceCandidate",
    "ProviderEvidenceCandidateSet",
    "ProviderEvidenceProfile",
    "ProviderEvidenceQueriesPort",
    "ProviderIdentityMismatch",
    "ProviderIdentityRejection",
    "ProviderMoneyNormalization",
    "ProviderNormalization",
    "ProviderQueriesPort",
    "ProviderReadModel",
    "RainWebhookVerifierPort",
    "Receipt",
    "ReconciliationReadModel",
    "ReusableAuditionEvidence",
    "ReusableEvidenceQuery",
    "ReusableEvidenceSet",
    "SettlementReport",
    "SettlementStatus",
    "TrustedProviderFacts",
    "UnitOfWork",
    "UnitOfWorkFactory",
    "UnknownHiddenSetError",
    "VerificationEventProof",
    "WebhookAttemptTransition",
    "WebhookAttemptTransitionsPort",
    "WebhookEvent",
    "WebhookInboxPort",
    "X402PaymentPort",
    "X402StatusPort",
    "labels_from_results",
]
